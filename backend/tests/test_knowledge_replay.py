"""Exercise the real write paths and temporal lookup against an isolated SQLite database."""

from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.database.init_db import init_db
from app.database.knowledge_history import KnowledgeRevision, init_knowledge_history
from app.database.session import ReplaySession, build_engine, get_db
from app.judge_demo import ATLAS_EVENTS
from app.main import create_app
from app.models.memory import Memory
from app.schemas.memory import IngestRequest
from app.services.conflict_engine.ingestion import IngestionService


def utc(value):
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)


def _ingest(db, event_index, learned_at):
    text, source_type, source_name = ATLAS_EVENTS[event_index]
    return IngestionService(settings=Settings(llm_provider="fallback", embedding_backend="hash")).ingest(
        db,
        IngestRequest(text=text, source_type=source_type, source_name=source_name, reported_at=learned_at),
    )


def _replay(client, cutoff, *, date="2026-11-29T12:00", context="scope:default", attribute="backend_framework"):
    response = client.post("/api/v1/knowledge/replay", json={
        "entity": "project_atlas", "attribute": attribute, "context_key": context,
        "valid_at": f"{date}Z", "known_at": f"{cutoff}Z",
    })
    assert response.status_code == 200, response.text
    return response.json()


def test_late_arrival_conflict_resolution_and_reset(tmp_path, monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "")
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "false")
    monkeypatch.setenv("ALLOW_DESTRUCTIVE_DEMO_ROUTES", "true")
    db_url = f"sqlite:///{tmp_path / 'replay.db'}"
    engine = build_engine(db_url)
    init_db(engine)
    init_knowledge_history(engine, started_at=utc("2026-11-24T00:00"))
    learned_at = utc("2026-11-25T09:00")
    sessions = sessionmaker(engine, class_=ReplaySession, autoflush=False, expire_on_commit=False)

    def get_test_db():
        with sessions(info={"knowledge_clock": lambda: learned_at}) as db:
            yield db

    app = create_app(run_init_db=False)
    app.dependency_overrides[get_db] = get_test_db

    with sessions(info={"knowledge_clock": lambda: learned_at}) as db:
        _ingest(db, 1, learned_at)
        learned_at = utc("2026-11-30T12:00")
        _ingest(db, 2, learned_at)
        original_revisions = db.scalar(select(func.count()).select_from(KnowledgeRevision))
        _ingest(db, 2, learned_at)
        assert db.scalar(select(func.count()).select_from(KnowledgeRevision)) == original_revisions

        for index in (5, 6):
            learned_at = utc("2026-12-01T09:00")
            _ingest(db, index, learned_at)

    with TestClient(app) as client:
        before = _replay(client, "2026-11-29T15:00")
        after = _replay(client, "2026-11-30T12:00")
        assert before["status"] == after["status"] == "SUPPORTED"
        assert [(c["value"], c["source_name"]) for c in before["claims"]] == [("Flask", "adr_001")]
        assert [(c["value"], c["source_name"]) for c in after["claims"]] == [("FastAPI", "commit_20261128")]
        assert _replay(client, "2026-11-30T12:00", date="2026-11-28T00:00")["claims"][0]["value"] == "FastAPI"
        assert _replay(client, "2026-11-30T12:00", date="2026-11-27T12:00")["claims"][0]["value"] == "Flask"
        assert _replay(client, "2026-11-30T12:00", attribute="deployment")["claims"][0]["status"] == "NEEDS_REVIEW"
        assert _replay(client, "2026-11-23T12:00")["status"] == "HISTORY_UNAVAILABLE"

        billing_context = "service:billing_service"
        billing_date = "2026-12-01T09:00"
        assert _replay(client, "2026-11-30T12:00", date=billing_date, context=billing_context)["status"] == "NOT_FOUND"
        assert _replay(client, "2026-12-01T09:00", date=billing_date, context=billing_context)["status"] == "CONFLICTING"
        conflicts = client.get("/api/v1/conflicts", params={"resolution_state": "OPEN"}).json()
        conflict = next(row for row in conflicts if row["resolution"] == "CONTRADICT")
        learned_at = utc("2026-12-01T10:00")
        resolved = client.post(f"/api/v1/conflicts/{conflict['id']}/resolve", json={
            "action": "REJECT_INCOMING", "explanation": "Confirmed the existing Sanic decision."
        })
        assert resolved.status_code == 200, resolved.text
        assert _replay(client, "2026-12-01T09:00", date=billing_date, context=billing_context)["status"] == "CONFLICTING"
        assert _replay(client, "2026-12-01T10:00", date=billing_date, context=billing_context)["status"] == "SUPPORTED"

        init_knowledge_history(engine)
        assert _replay(client, "2026-11-29T15:00") == before
        learned_at = utc("2026-12-01T11:00")
        assert client.post("/api/v1/demo/reset").status_code == 200
        assert _replay(client, "2026-11-29T15:00")["status"] == "HISTORY_UNAVAILABLE"
        assert _replay(client, "2026-12-01T11:00")["status"] == "NOT_FOUND"
        with sessions() as db:
            assert db.scalar(select(func.count()).select_from(KnowledgeRevision)) == 0
    engine.dispose()


def test_existing_database_baseline_and_rolled_back_update(tmp_path):
    engine = build_engine(f"sqlite:///{tmp_path / 'existing.db'}")
    init_db(engine)
    with Session(engine) as db:
        _ingest(db, 1, utc("2026-11-20T09:00"))

    baseline = utc("2026-11-25T12:00")
    init_knowledge_history(engine, started_at=baseline)
    with ReplaySession(engine, info={"knowledge_clock": lambda: utc("2026-11-26T12:00")}) as db:
        row = db.scalar(select(Memory).where(Memory.value == "Flask"))
        row.value = "Rolled back"
        db.flush()
        db.rollback()
        db.commit()
        revision = db.scalars(select(KnowledgeRevision)).one()
        assert "Flask" in {claim["value"] for claim in revision.claims}
        assert "Rolled back" not in {claim["value"] for claim in revision.claims}
    engine.dispose()

"""Tests for Milestone 4 additive backend APIs: demo load/reset, dashboard summary, memory detail/search, graph, timeline, and evaluations."""

from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.database.init_db import init_db
from app.database.session import build_engine, get_db
from app.main import create_app
from app.services.conflict_engine.ingestion import IngestionService
from app.services.extraction.extractor import FactExtractor
from app.services.extraction.fallback_provider import FallbackExtractor
from app.services.retrieval.embedder import Embedder


DEMO_REF = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)


def _make_client(tmp_path):
    db_file = tmp_path / "m4_api.db"
    engine = build_engine(f"sqlite:///{db_file}")
    init_db(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    app = create_app(run_init_db=False)

    cfg = Settings(llm_provider="fallback", embedding_backend="hash")
    ingest_svc = IngestionService(
        extractor=FactExtractor(primary_provider=FallbackExtractor()),
        embedder=Embedder(backend="hash"),
        settings=cfg,
        clock=lambda: DEMO_REF,
    )

    def override_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    from app.api.routes.memories import get_ingestion_service

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_ingestion_service] = lambda: ingest_svc
    return engine, app


def test_demo_load_dashboard_explorer_graph_timeline_and_eval(tmp_path):
    """Exercise /demo/load, /dashboard/summary, /memories filters+detail, /graph, /timeline, /evaluations, and /demo/reset."""
    engine, app = _make_client(tmp_path)

    with TestClient(app) as client:
        # 1. Load Project Atlas demo dataset via real ingestion pipeline
        loaded = client.post("/api/v1/demo/load")
        assert loaded.status_code == 200
        body = loaded.json()
        assert body["status"] == "loaded"
        assert body["events_ingested"] == 7

        summary = body["summary"]
        # Bottle (hist), Flask (hist), PostgreSQL (curr), Render (needs_review due to Flask->FastAPI),
        # FastAPI (curr), Django (curr), Node.js (pending_review),
        # Sanic (curr billing_service), Tornado (disputed contradiction on billing_service)
        assert summary["total_memories"] == 9
        assert summary["active_memories"] == 4
        assert summary["historical_memories"] == 2
        assert summary["pending_review"] == 2
        assert summary["disputed_memories"] == 1
        assert summary["open_conflicts"] == 3
        assert summary["sources_count"] == 7
        assert len(summary["recent_activity"]) >= 7

        # 2. Dashboard summary endpoint matches
        dash = client.get("/api/v1/dashboard/summary")
        assert dash.status_code == 200
        assert dash.json()["total_memories"] == 9

        # 3. Memory Explorer filters (q, as_of, sort, detail)
        search_res = client.get("/api/v1/memories", params={"q": "FastAPI", "sort": "relevance"})
        assert search_res.status_code == 200
        assert len(search_res.json()) == 1
        fastapi_id = search_res.json()[0]["id"]

        hist_2024 = client.get("/api/v1/memories", params={"as_of": "2024-06-15T00:00:00Z"})
        assert hist_2024.status_code == 200
        assert any(m["value"] == "Bottle" for m in hist_2024.json())

        detail = client.get(f"/api/v1/memories/{fastapi_id}/detail")
        assert detail.status_code == 200
        d_json = detail.json()
        assert d_json["memory"]["value"] == "FastAPI"
        assert len(d_json["relationships"]) >= 2  # SUPERSEDES Flask, COEXISTS_WITH Django, CONFLICTS_WITH Node.js
        assert len(d_json["history_chain"]) >= 3  # Bottle, Flask, FastAPI

        # 4. Graph endpoint
        graph = client.get("/api/v1/graph", params={"entity": "project_atlas"})
        assert graph.status_code == 200
        g_json = graph.json()
        node_types = {n["node_type"] for n in g_json["nodes"]}
        edge_types = {e["relation_type"] for e in g_json["edges"]}
        assert {"entity", "memory", "source"}.issubset(node_types)
        assert {"SUPERSEDES", "COEXISTS_WITH", "CONFLICTS_WITH", "SUPPORTS", "DEPENDS_ON"}.issubset(edge_types)

        # 5. Timeline endpoint
        timeline = client.get("/api/v1/timeline", params={"entity": "project_atlas"})
        assert timeline.status_code == 200
        entries = timeline.json()["entries"]
        assert len(entries) == 9
        values = [e["value"] for e in entries]
        assert {"Bottle", "Flask", "FastAPI", "Sanic", "Tornado"}.issubset(set(values))

        # Genuine framework contradiction query (Sanic vs Tornado on billing_service)
        q_billing = client.post(
            "/api/v1/query",
            json={"question": "Does the Atlas billing service use Tornado?", "reference_date": "2026-12-01T12:00:00Z"},
        )
        assert q_billing.status_code == 200
        assert q_billing.json()["status"] == "CONFLICTING"
        assert "Sanic" in q_billing.json()["answer"] and "Tornado" in q_billing.json()["answer"]

        # 6. Query shortcuts without explicit entity name ("admin service", "Why was Flask replaced?")
        q_admin = client.post(
            "/api/v1/query",
            json={"question": "What does the admin service use?", "reference_date": "2026-12-01T12:00:00Z"},
        )
        assert q_admin.status_code == 200
        assert "Django" in q_admin.json()["answer"]

        q_flask = client.post(
            "/api/v1/query",
            json={"question": "Why was Flask replaced?", "reference_date": "2026-12-01T12:00:00Z"},
        )
        assert q_flask.status_code == 200
        assert q_flask.json()["status"] == "UNCERTAIN"
        assert "Flask" in q_flask.json()["answer"]

        # 7. Evaluations endpoints (run + latest + fresh untouched preserved endpoints)
        eval_run = client.post("/api/v1/evaluations/run", params={"embedding_backend": "hash"})
        assert eval_run.status_code == 200
        ev_json = eval_run.json()
        assert ev_json["dataset_size"] == 22
        assert ev_json["metrics"]["overall_pass_rate"] == 1.0

        eval_latest = client.get("/api/v1/evaluations/latest")
        assert eval_latest.status_code == 200
        assert eval_latest.json()["dataset_size"] == 22

        fresh_fallback = client.get("/api/v1/evaluations/fresh/latest")
        assert fresh_fallback.status_code == 200
        assert fresh_fallback.json()["dataset_size"] == 28
        assert fresh_fallback.json()["evaluation_kind"] == "original_untouched"

        fresh_gemini = client.get("/api/v1/evaluations/fresh-gemini/latest")
        assert fresh_gemini.status_code == 200
        assert fresh_gemini.json()["dataset_size"] == 9
        assert fresh_gemini.json()["evaluation_kind"] == "original_untouched"

        # 7. Demo reset clears memory tables cleanly
        reset = client.post("/api/v1/demo/reset")
        assert reset.status_code == 200
        assert reset.json()["total_memories"] == 0

        # 8. Safe preserve_existing=true demo seeding keeps existing user data intact
        custom = client.post(
            "/api/v1/memories/ingest",
            json={
                "text": "UserProject uses PostgreSQL.",
                "source_type": "official_doc",
                "source_name": "user_notes",
                "reference_date": "2026-12-01T12:00:00Z",
            },
        )
        assert custom.status_code == 200
        seeded = client.post("/api/v1/demo/load", params={"preserve_existing": "true"})
        assert seeded.status_code == 200
        assert seeded.json()["summary"]["total_memories"] == 10  # 1 user + 9 Project Atlas demo memories

    engine.dispose()

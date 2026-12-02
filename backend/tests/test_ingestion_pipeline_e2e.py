"""End-to-end integration tests for the Project Atlas scenario, provenance, idempotency, and API."""

from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.enums import (
    MemoryStatus,
    RelationType,
    ResolutionCategory,
    ResolutionState,
    SourceType,
    TemporalPrecision,
    VerificationStatus,
)
from app.database.init_db import init_db
from app.database.session import build_engine, get_db
from app.main import create_app
from app.models.memory import ConflictRecord, Memory, MemoryProvenance, MemoryRelationship, Source
from app.schemas.memory import IngestRequest
from app.services.conflict_engine.ingestion import IngestionService
from app.services.extraction.extractor import FactExtractor
from app.services.extraction.fallback_provider import FallbackExtractor
from app.services.retrieval.embedder import Embedder
from app.services.temporal.validity import ensure_utc


FIXED_REF_DATE = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)


def _make_service(backend: str = "hash") -> IngestionService:
    settings = Settings(
        llm_provider="fallback",
        embedding_backend=backend,
    )
    return IngestionService(
        extractor=FactExtractor(primary_provider=FallbackExtractor()),
        embedder=Embedder(model_name="all-MiniLM-L6-v2", backend=backend),
        settings=settings,
        clock=lambda: FIXED_REF_DATE,
    )


def test_project_atlas_full_pipeline_with_real_embeddings(tmp_path):
    """
    Execute all 4 Project Atlas scenarios end-to-end using real all-MiniLM-L6-v2 embeddings
    and a fixed December 1, 2026 reference date.
    """
    db_file = tmp_path / "atlas_e2e.db"
    engine = build_engine(f"sqlite:///{db_file}")
    init_db(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    service = _make_service(backend="sentence_transformers")

    with Session() as db:
        # Scenario 1: INSERT atomic facts ("Flask" and "PostgreSQL") with UNKNOWN valid_from
        r1 = service.ingest(
            db,
            IngestRequest(
                text="Project Atlas uses Flask with PostgreSQL.",
                source_type=SourceType.ARCHITECTURE_DECISION,
                source_name="adr_001",
                reference_date=FIXED_REF_DATE,
            ),
        )
        assert len(r1.decisions) == 2
        assert all(d.resolution == ResolutionCategory.INSERT for d in r1.decisions)

        flask_mem = db.query(Memory).filter(Memory.normalized_value == "flask").one()
        pg_mem = db.query(Memory).filter(Memory.normalized_value == "postgresql").one()
        assert flask_mem.status == MemoryStatus.CURRENT
        assert flask_mem.valid_from is None
        assert flask_mem.temporal_precision == TemporalPrecision.UNKNOWN
        assert pg_mem.status == MemoryStatus.CURRENT
        assert len(flask_mem.embedding_json or []) == 384

        # Scenario 2: SUPERSEDE Flask -> FastAPI on Nov 28, 2026; preserve Flask as HISTORICAL
        r2 = service.ingest(
            db,
            IngestRequest(
                text="On November 28, 2026, Project Atlas migrated from Flask to FastAPI.",
                source_type=SourceType.COMMIT,
                source_name="commit_mig_20261128",
                reference_date=FIXED_REF_DATE,
            ),
        )
        assert len(r2.decisions) == 1
        assert r2.decisions[0].resolution == ResolutionCategory.SUPERSEDE

        db.refresh(flask_mem)
        fastapi_mem = db.query(Memory).filter(Memory.normalized_value == "fastapi").one()
        assert flask_mem.status == MemoryStatus.HISTORICAL
        assert ensure_utc(flask_mem.valid_to) == datetime(2026, 11, 28, tzinfo=timezone.utc)
        assert fastapi_mem.status == MemoryStatus.CURRENT
        assert ensure_utc(fastapi_mem.valid_from) == datetime(2026, 11, 28, tzinfo=timezone.utc)
        assert fastapi_mem.valid_to is None

        sup_rel = db.query(MemoryRelationship).filter(
            MemoryRelationship.relation_type == RelationType.SUPERSEDES
        ).one()
        assert sup_rel.source_memory_id == fastapi_mem.id
        assert sup_rel.target_memory_id == flask_mem.id

        # Scenario 3: COEXIST ("The Atlas admin service uses Django.")
        r3 = service.ingest(
            db,
            IngestRequest(
                text="The Atlas admin service uses Django.",
                source_type=SourceType.USER_STATEMENT,
                source_name="eng_standup",
                reference_date=FIXED_REF_DATE,
            ),
        )
        assert len(r3.decisions) == 1
        assert r3.decisions[0].resolution == ResolutionCategory.COEXIST

        django_mem = db.query(Memory).filter(Memory.normalized_value == "django").one()
        assert django_mem.status == MemoryStatus.CURRENT
        assert django_mem.context_key == "service:admin_service"
        db.refresh(fastapi_mem)
        assert fastapi_mem.status == MemoryStatus.CURRENT

        coex_rel = db.query(MemoryRelationship).filter(
            MemoryRelationship.relation_type == RelationType.COEXISTS_WITH
        ).one()
        assert coex_rel.source_memory_id == django_mem.id
        assert coex_rel.target_memory_id == fastapi_mem.id

        # Scenario 4: Hedged Node.js statement -> REVIEW (must NOT overwrite FastAPI)
        r4 = service.ingest(
            db,
            IngestRequest(
                text="I think Project Atlas now uses Node.js, but I'm not sure.",
                source_type=SourceType.CHAT,
                source_name="slack_random",
                reference_date=FIXED_REF_DATE,
            ),
        )
        assert len(r4.decisions) == 1
        assert r4.decisions[0].resolution == ResolutionCategory.REVIEW
        assert r4.decisions[0].resolution_state == ResolutionState.OPEN
        assert "hedg" in r4.decisions[0].reasoning_summary.lower()

        db.refresh(fastapi_mem)
        assert fastapi_mem.status == MemoryStatus.CURRENT
        node_mem = db.query(Memory).filter(Memory.normalized_value == "nodejs").one()
        assert node_mem.status == MemoryStatus.PENDING_REVIEW
        assert node_mem.verification_status == VerificationStatus.UNVERIFIED

        conflict_edge = db.query(MemoryRelationship).filter(
            MemoryRelationship.relation_type == RelationType.CONFLICTS_WITH
        ).one()
        assert conflict_edge.source_memory_id == node_mem.id
        assert conflict_edge.target_memory_id == fastapi_mem.id

    engine.dispose()


def test_paraphrased_duplicates_provenance_and_idempotency(tmp_path):
    """Paraphrased duplicate merges provenance & boosts confidence; repeated source replays idempotently."""
    db_file = tmp_path / "dup_idempotent.db"
    engine = build_engine(f"sqlite:///{db_file}")
    init_db(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    service = _make_service(backend="hash")

    with Session() as db:
        first = service.ingest(
            db,
            IngestRequest(
                text="Project Atlas uses PostgreSQL.",
                source_type=SourceType.CHAT,
                source_name="alice_chat",
                reported_at=FIXED_REF_DATE,
                reference_date=FIXED_REF_DATE,
            ),
        )
        assert first.decisions[0].resolution == ResolutionCategory.INSERT
        mem_id = first.decisions[0].resulting_memory_id
        initial_conf = db.get(Memory, mem_id).confidence

        # Exact repeated ingestion with same source_name + raw_text + reported_at -> idempotent replay
        replay = service.ingest(
            db,
            IngestRequest(
                text="Project Atlas uses PostgreSQL.",
                source_type=SourceType.CHAT,
                source_name="alice_chat",
                reported_at=FIXED_REF_DATE,
                reference_date=FIXED_REF_DATE,
            ),
        )
        assert replay.idempotent_replay is True
        assert db.query(Source).count() == 1
        assert db.query(Memory).count() == 1
        assert db.query(MemoryProvenance).count() == 1

        # Paraphrased duplicate from a DIFFERENT source -> DUPLICATE_MERGE corroboration
        paraphrase = service.ingest(
            db,
            IngestRequest(
                text="Project Atlas uses Postgres DB.",
                source_type=SourceType.OFFICIAL_DOC,
                source_name="architecture_wiki",
                reported_at=FIXED_REF_DATE,
                reference_date=FIXED_REF_DATE,
            ),
        )
        assert paraphrase.idempotent_replay is False
        assert paraphrase.decisions[0].resolution == ResolutionCategory.DUPLICATE_MERGE
        assert paraphrase.decisions[0].resulting_memory_id == mem_id
        assert db.query(Memory).count() == 1
        assert db.query(MemoryProvenance).count() == 2

        updated_mem = db.get(Memory, mem_id)
        assert updated_mem.confidence > initial_conf
        assert {p.source.source_name for p in updated_mem.provenances} == {"alice_chat", "architecture_wiki"}

    engine.dispose()


def test_transaction_atomicity_on_mid_ingestion_failure(tmp_path, monkeypatch):
    """If persistence fails on the second claim in a batch, the entire transaction rolls back cleanly."""
    db_file = tmp_path / "atomic.db"
    engine = build_engine(f"sqlite:///{db_file}")
    init_db(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    service = _make_service(backend="hash")

    from app.services.conflict_engine import ingestion as ing_mod

    original_apply = ing_mod.apply_classification_decision
    call_count = {"n": 0}

    def fail_on_second(*args, **kwargs):
        call_count["n"] += 1
        if call_count["n"] == 2:
            raise RuntimeError("Simulated mid-batch DB failure")
        return original_apply(*args, **kwargs)

    monkeypatch.setattr(ing_mod, "apply_classification_decision", fail_on_second)

    with Session() as db:
        try:
            service.ingest(
                db,
                IngestRequest(
                    text="Project Atlas uses Flask with PostgreSQL.",
                    source_name="batch_test",
                    reference_date=FIXED_REF_DATE,
                ),
            )
            raise AssertionError("Expected RuntimeError was not raised")
        except RuntimeError:
            pass

        # Zero partial Source, Memory, or ConflictRecord rows persisted
        assert db.query(Source).count() == 0
        assert db.query(Memory).count() == 0
        assert db.query(ConflictRecord).count() == 0

    engine.dispose()


def test_ingest_memories_and_conflicts_http_endpoints(tmp_path):
    """Verify POST /memories/ingest, GET /memories, GET /memories/{id}, and GET /conflicts."""
    db_file = tmp_path / "http_m2.db"
    engine = build_engine(f"sqlite:///{db_file}")
    init_db(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    app = create_app(run_init_db=False)
    service = _make_service(backend="hash")

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    from app.api.routes.memories import get_ingestion_service

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_ingestion_service] = lambda: service

    with TestClient(app) as client:
        r1 = client.post(
            "/api/v1/memories/ingest",
            json={
                "text": "Project Atlas uses Flask with PostgreSQL.",
                "source_type": "architecture_decision",
                "source_name": "adr_001",
                "reference_date": "2026-12-01T12:00:00Z",
            },
        )
        assert r1.status_code == 200
        assert len(r1.json()["decisions"]) == 2

        r2 = client.post(
            "/api/v1/memories/ingest",
            json={
                "text": "On November 28, 2026, Project Atlas migrated from Flask to FastAPI.",
                "source_type": "commit",
                "source_name": "commit_002",
                "reference_date": "2026-12-01T12:00:00Z",
            },
        )
        assert r2.status_code == 200
        assert r2.json()["decisions"][0]["resolution"] == "SUPERSEDE"

        # Unreliable source should be REJECTed via HTTP and leave active memory untouched
        r_reject = client.post(
            "/api/v1/memories/ingest",
            json={
                "text": "Project Atlas uses COBOL.",
                "source_type": "unverified_rumor",
                "source_name": "anon_rumor",
                "reference_date": "2026-12-01T12:00:00Z",
            },
        )
        assert r_reject.status_code == 200
        assert r_reject.json()["decisions"][0]["resolution"] == "REJECT"

        mems_current = client.get("/api/v1/memories", params={"entity": "project_atlas", "status": "CURRENT"})
        assert mems_current.status_code == 200
        values = {m["normalized_value"] for m in mems_current.json()}
        assert values == {"fastapi", "postgresql"}

        mems_hist = client.get("/api/v1/memories", params={"status": "HISTORICAL"})
        assert mems_hist.status_code == 200
        assert len(mems_hist.json()) == 1
        flask_id = mems_hist.json()[0]["id"]

        detail = client.get(f"/api/v1/memories/{flask_id}")
        assert detail.status_code == 200
        assert len(detail.json()["provenances"]) == 1

        conflicts = client.get("/api/v1/conflicts")
        assert conflicts.status_code == 200
        resolutions = [c["resolution"] for c in conflicts.json()]
        assert "SUPERSEDE" in resolutions
        assert "REJECT" in resolutions

    engine.dispose()


def test_contradict_and_non_overlapping_historical_e2e(tmp_path):
    """Confident contradiction preserves existing memory and creates DISPUTED + OPEN conflict; historical range inserts cleanly."""
    db_file = tmp_path / "contradict_hist.db"
    engine = build_engine(f"sqlite:///{db_file}")
    init_db(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    service = _make_service(backend="hash")

    with Session() as db:
        service.ingest(
            db,
            IngestRequest(
                text="On November 28, 2026, Project Atlas migrated from Flask to FastAPI.",
                source_type=SourceType.COMMIT,
                source_name="commit_01",
                reference_date=FIXED_REF_DATE,
            ),
        )

        # Simultaneous confident contradiction without transition -> CONTRADICT (not overwrite!)
        contra = service.ingest(
            db,
            IngestRequest(
                text="Project Atlas uses Ruby on Rails.",
                source_type=SourceType.USER_STATEMENT,
                source_name="conflicting_doc",
                reference_date=FIXED_REF_DATE,
            ),
        )
        assert contra.decisions[0].resolution == ResolutionCategory.CONTRADICT
        assert contra.decisions[0].resolution_state == ResolutionState.OPEN
        fastapi = db.query(Memory).filter(Memory.normalized_value == "fastapi").one()
        rails = db.query(Memory).filter(Memory.normalized_value == "ruby on rails").one()
        assert fastapi.status == MemoryStatus.CURRENT
        assert rails.status == MemoryStatus.DISPUTED

        # Non-overlapping bounded historical interval [2024, 2025) -> INSERT as HISTORICAL
        hist = service.ingest(
            db,
            IngestRequest(
                text="Project Atlas used Bottle from 2024 to 2025.",
                source_type=SourceType.OFFICIAL_DOC,
                source_name="legacy_notes",
                reference_date=FIXED_REF_DATE,
            ),
        )
        assert hist.decisions[0].resolution == ResolutionCategory.INSERT
        bottle = db.query(Memory).filter(Memory.normalized_value == "bottle").one()
        assert bottle.status == MemoryStatus.HISTORICAL
        db.refresh(fastapi)
        assert fastapi.status == MemoryStatus.CURRENT

    engine.dispose()



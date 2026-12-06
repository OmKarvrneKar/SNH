"""Tests for downstream DEPENDS_ON edge linking and NEEDS_REVIEW propagation."""

from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.enums import (
    ManualResolutionAction,
    MemoryStatus,
    RelationType,
    ResolutionState,
    SourceType,
)
from app.database.init_db import init_db
from app.database.session import build_engine, get_db
from app.main import create_app
from app.models.memory import (
    ConflictRecord,
    Memory,
    MemoryProvenance,
    MemoryRelationship,
)
from app.schemas.conflict import ConflictResolveRequest
from app.schemas.memory import IngestRequest
from app.services.conflict_engine.dependency_tracker import add_dependency_edge_if_absent
from app.services.conflict_engine.ingestion import IngestionService
from app.services.conflict_engine.manual_resolution import ManualConflictResolver
from app.services.extraction.extractor import FactExtractor
from app.services.extraction.fallback_provider import FallbackExtractor
from app.services.retrieval.embedder import Embedder


FIXED_NOW = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)


def _setup_session(tmp_path, db_name: str = "dep.db"):
    engine = build_engine(f"sqlite:///{tmp_path / db_name}")
    init_db(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    cfg = Settings(llm_provider="fallback", embedding_backend="hash")
    svc = IngestionService(
        extractor=FactExtractor(primary_provider=FallbackExtractor()),
        embedder=Embedder(backend="hash"),
        settings=cfg,
        clock=lambda: FIXED_NOW,
    )
    return engine, SessionLocal, svc


def test_automatic_depends_on_linking_is_order_independent(tmp_path):
    """DEPENDS_ON links deployment -> backend_framework regardless of ingestion order."""
    # Order A: deployment before backend_framework
    eng_a, SessA, svc_a = _setup_session(tmp_path, "order_a.db")
    with SessA() as db:
        svc_a.ingest(
            db,
            IngestRequest(
                text="Project Atlas is deployed on Render.",
                source_type=SourceType.MANUAL,
                source_name="infra_doc",
                reference_date=FIXED_NOW,
            ),
        )
        svc_a.ingest(
            db,
            IngestRequest(
                text="Project Atlas uses FastAPI.",
                source_type=SourceType.MANUAL,
                source_name="arch_doc",
                reference_date=FIXED_NOW,
            ),
        )
        dep = db.query(Memory).filter(Memory.attribute == "deployment").one()
        fw = db.query(Memory).filter(Memory.attribute == "backend_framework").one()
        edge = (
            db.query(MemoryRelationship)
            .filter(
                MemoryRelationship.source_memory_id == dep.id,
                MemoryRelationship.target_memory_id == fw.id,
                MemoryRelationship.relation_type == RelationType.DEPENDS_ON,
            )
            .first()
        )
        assert edge is not None
    eng_a.dispose()

    # Order B: backend_framework before deployment
    eng_b, SessB, svc_b = _setup_session(tmp_path, "order_b.db")
    with SessB() as db:
        svc_b.ingest(
            db,
            IngestRequest(
                text="Project Atlas uses FastAPI.",
                source_type=SourceType.MANUAL,
                source_name="arch_doc",
                reference_date=FIXED_NOW,
            ),
        )
        svc_b.ingest(
            db,
            IngestRequest(
                text="Project Atlas is deployed on Render.",
                source_type=SourceType.MANUAL,
                source_name="infra_doc",
                reference_date=FIXED_NOW,
            ),
        )
        dep = db.query(Memory).filter(Memory.attribute == "deployment").one()
        fw = db.query(Memory).filter(Memory.attribute == "backend_framework").one()
        edge = (
            db.query(MemoryRelationship)
            .filter(
                MemoryRelationship.source_memory_id == dep.id,
                MemoryRelationship.target_memory_id == fw.id,
                MemoryRelationship.relation_type == RelationType.DEPENDS_ON,
            )
            .first()
        )
        assert edge is not None
    eng_b.dispose()


def test_supersede_propagates_needs_review_multihop_and_preserves_history_and_cycles(tmp_path):
    """Superseding Flask flags Render and 2nd-hop explicit dependents as NEEDS_REVIEW without losing provenance or looping on cycles."""
    engine, SessionLocal, svc = _setup_session(tmp_path, "supersede_prop.db")
    with SessionLocal() as db:
        svc.ingest(
            db,
            IngestRequest(
                text="Project Atlas uses Flask with PostgreSQL. It is deployed on Render.",
                source_type=SourceType.OFFICIAL_DOC,
                source_name="architecture_doc_v2",
                source_reliability=0.90,
                reference_date=datetime(2025, 4, 1, tzinfo=timezone.utc),
            ),
        )
        svc.ingest(
            db,
            IngestRequest(
                text="Staging server uses Redis.",
                source_type=SourceType.OFFICIAL_DOC,
                source_name="cache_doc",
                source_reliability=0.90,
                reference_date=datetime(2025, 4, 2, tzinfo=timezone.utc),
            ),
        )

        flask = db.query(Memory).filter(Memory.value == "Flask").one()
        render = db.query(Memory).filter(Memory.value == "Render").one()
        postgres = db.query(Memory).filter(Memory.value == "PostgreSQL").one()
        redis = db.query(Memory).filter(Memory.value == "Redis").one()

        # Render auto-depends on Flask; also create a 2nd-hop chain Redis -> Render and an artificial cycle Flask -> Redis
        add_dependency_edge_if_absent(db, redis.id, render.id, {"rule": "explicit_test_hop2"})
        add_dependency_edge_if_absent(db, flask.id, redis.id, {"rule": "explicit_cycle_guard_test"})
        db.commit()

        render_prov_before = (
            db.query(MemoryProvenance).filter(MemoryProvenance.memory_id == render.id).count()
        )
        assert render_prov_before >= 1

        # Supersede Flask -> FastAPI
        svc.ingest(
            db,
            IngestRequest(
                text="On October 15, 2025, Project Atlas migrated from Flask to FastAPI.",
                source_type=SourceType.COMMIT,
                source_name="migration_notes",
                source_reliability=0.88,
                reference_date=datetime(2025, 10, 15, tzinfo=timezone.utc),
            ),
        )

        db.expire_all()
        flask = db.get(Memory, flask.id)
        render = db.get(Memory, render.id)
        postgres = db.get(Memory, postgres.id)
        redis = db.get(Memory, redis.id)
        fastapi = db.query(Memory).filter(Memory.value == "FastAPI").one()

        assert flask.status == MemoryStatus.HISTORICAL
        assert flask.valid_to is not None
        assert fastapi.status == MemoryStatus.CURRENT

        # Dependent 1-hop (Render) and 2-hop (Redis) memories are marked NEEDS_REVIEW
        assert render.status == MemoryStatus.NEEDS_REVIEW
        assert redis.status == MemoryStatus.NEEDS_REVIEW
        # Independent memory (PostgreSQL) remains CURRENT
        assert postgres.status == MemoryStatus.CURRENT

        # Render preserves its original value, confidence, and provenance
        assert render.value == "Render"
        render_prov_after = (
            db.query(MemoryProvenance).filter(MemoryProvenance.memory_id == render.id).count()
        )
        assert render_prov_after == render_prov_before

        # Propagated edge from Render -> FastAPI exists
        prop_edge = (
            db.query(MemoryRelationship)
            .filter(
                MemoryRelationship.source_memory_id == render.id,
                MemoryRelationship.target_memory_id == fastapi.id,
                MemoryRelationship.relation_type == RelationType.DEPENDS_ON,
            )
            .first()
        )
        assert prop_edge is not None

        # Open conflict records exist for downstream review
        open_dep_conflicts = (
            db.query(ConflictRecord)
            .filter(
                ConflictRecord.detected_relationship == "UPSTREAM_DEPENDENCY_CHANGED",
                ConflictRecord.resolution_state == ResolutionState.OPEN,
            )
            .all()
        )
        flagged_ids = {c.existing_memory_id for c in open_dep_conflicts}
        assert {render.id, redis.id}.issubset(flagged_ids)

    engine.dispose()


def test_manual_accept_incoming_propagates_needs_review_and_allows_confirming_downstream(tmp_path):
    """Manual ACCEPT_INCOMING flags dependent memories NEEDS_REVIEW; rejecting the review restores CURRENT."""
    engine, SessionLocal, svc = _setup_session(tmp_path, "manual_prop.db")
    resolver = ManualConflictResolver(clock=lambda: FIXED_NOW)

    with SessionLocal() as db:
        svc.ingest(
            db,
            IngestRequest(
                text="Project Mercury uses Django.",
                source_type=SourceType.OFFICIAL_DOC,
                source_name="mercury_spec",
                source_reliability=0.92,
                reference_date=FIXED_NOW,
            ),
        )
        svc.ingest(
            db,
            IngestRequest(
                text="Project Mercury is deployed on Fly.io.",
                source_type=SourceType.OFFICIAL_DOC,
                source_name="mercury_infra",
                source_reliability=0.90,
                reference_date=FIXED_NOW,
            ),
        )
        # Low-confidence conflicting framework enters NEEDS_REVIEW + OPEN conflict
        svc.ingest(
            db,
            IngestRequest(
                text="Maybe Project Mercury uses Express.",
                source_type=SourceType.CHAT,
                source_name="slack_rumor",
                source_reliability=0.58,
                reference_date=FIXED_NOW,
            ),
        )

        conflict = (
            db.query(ConflictRecord)
            .filter(ConflictRecord.resolution_state == ResolutionState.OPEN)
            .one()
        )
        resolver.resolve(
            db,
            conflict.id,
            ConflictResolveRequest(
                action=ManualResolutionAction.ACCEPT_INCOMING,
                explanation="Architecture lead confirmed migration to Express.",
                resolved_by="lead_architect",
            ),
        )

        db.expire_all()
        django = db.query(Memory).filter(Memory.value == "Django").one()
        express = db.query(Memory).filter(Memory.value == "Express").one()
        fly = db.query(Memory).filter(Memory.value == "Fly.io").one()

        assert django.status == MemoryStatus.HISTORICAL
        assert express.status == MemoryStatus.CURRENT
        assert fly.status == MemoryStatus.NEEDS_REVIEW

        dep_conflict = (
            db.query(ConflictRecord)
            .filter(
                ConflictRecord.existing_memory_id == fly.id,
                ConflictRecord.detected_relationship == "UPSTREAM_DEPENDENCY_CHANGED",
                ConflictRecord.resolution_state == ResolutionState.OPEN,
            )
            .one()
        )

        # Reviewer confirms Fly.io deployment remains valid via REJECT_INCOMING on the review alert
        resolver.resolve(
            db,
            dep_conflict.id,
            ConflictResolveRequest(
                action=ManualResolutionAction.REJECT_INCOMING,
                explanation="Verified Fly.io configuration updated for Express.",
                resolved_by="devops_owner",
                supporting_evidence="Dockerfile updated on Fly.io for Node runtime.",
            ),
        )

        db.expire_all()
        fly = db.get(Memory, fly.id)
        assert fly.status == MemoryStatus.CURRENT
        prov_rows = (
            db.query(MemoryProvenance).filter(MemoryProvenance.memory_id == fly.id).count()
        )
        assert prov_rows == 2  # Original source + manual verification provenance

    engine.dispose()


def test_demo_load_exposes_depends_on_graph_and_upstream_review_http(tmp_path):
    """Verify HTTP /demo/load, /graph DEPENDS_ON filter, and resolving UPSTREAM_DEPENDENCY_CHANGED."""
    engine, SessionLocal, svc = _setup_session(tmp_path, "http_prop.db")
    app = create_app(run_init_db=False)

    def override_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    from app.api.routes.memories import get_ingestion_service

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_ingestion_service] = lambda: svc

    with TestClient(app) as client:
        events = [
            ("Project Atlas uses Flask with PostgreSQL. It is deployed on Render.", "architecture_decision", "adr_001"),
            ("On November 28, 2026, Project Atlas migrated from Flask to FastAPI.", "commit", "commit_20261128"),
        ]
        ingest_results = []
        for text, source_type, source_name in events:
            res = client.post(
                "/api/v1/memories/ingest",
                json={
                    "text": text,
                    "source_type": source_type,
                    "source_name": source_name,
                    "reference_date": "2026-12-01T12:00:00Z",
                },
            )
            assert res.status_code == 200
            ingest_results.append(res)
        dash = client.get("/api/v1/dashboard/summary")
        assert dash.status_code == 200
        assert dash.json()["pending_review"] == 1

        dep_graph = client.get("/api/v1/graph", params={"relation_type": "DEPENDS_ON"})
        assert dep_graph.status_code == 200
        dep_edges = dep_graph.json()["edges"]
        assert len(dep_edges) >= 2  # Render->Flask (historical link) and Render->FastAPI (propagated)
        assert all(e["relation_type"] == "DEPENDS_ON" for e in dep_edges)

        open_conflicts = client.get("/api/v1/conflicts", params={"resolution_state": "OPEN"}).json()
        dep_alert = next(
            c for c in open_conflicts if c["detected_relationship"] == "UPSTREAM_DEPENDENCY_CHANGED"
        )
        assert dep_alert["incoming_memory_id"] is None

        resolve_res = client.post(
            f"/api/v1/conflicts/{dep_alert['id']}/resolve",
            json={
                "action": "REJECT_INCOMING",
                "explanation": "Confirmed Render service redeployed cleanly for FastAPI.",
                "resolved_by": "sre_reviewer",
            },
        )
        assert resolve_res.status_code == 200
        assert resolve_res.json()["existing_memory"]["status"] == "CURRENT"

        # Impact analysis endpoint & non-mutating preview
        fastapi_id = ingest_results[1].json()["decisions"][0]["resulting_memory_id"]
        exp = ingest_results[1].json()["decisions"][0]["explanation"]
        assert exp is not None
        assert exp["confidence_components"]["is_calibrated"] is False
        assert "heuristic" in exp["confidence_components"]["calibration_note"].lower()
        assert exp["context_comparison"] == "MATCH"

        impact_res = client.get(f"/api/v1/impact/{fastapi_id}", params={"max_hops": 4})
        assert impact_res.status_code == 200
        imp = impact_res.json()
        assert imp["previous_value"] == "Flask"
        assert imp["new_value"] == "FastAPI"
        assert imp["direct_count"] >= 1

        preview_res = client.post(
            "/api/v1/impact/preview",
            json={"target_memory_id": fastapi_id, "proposed_value": "Litestar", "max_hops": 4},
        )
        assert preview_res.status_code == 200
        preview_body = preview_res.json()
        assert preview_body["new_value"] == "Litestar"
        assert preview_body["affected_memories"][0]["memory"]["status"] == "CURRENT"  # Non-mutating!
        assert "Litestar" in preview_body["affected_memories"][0]["reason_for_review"]
        assert "Flask" not in preview_body["affected_memories"][0]["reason_for_review"]
        assert preview_body["affected_memories"][0]["open_conflict_id"] is None

    engine.dispose()


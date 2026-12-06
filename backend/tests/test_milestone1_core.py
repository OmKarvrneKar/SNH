"""Milestone 1 verification: config, 7-table schema/indexes, FK integrity, and health endpoint."""

from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.enums import (
    CertaintyLevel,
    EntityType,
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
from app.models.memory import (
    ConflictRecord,
    Entity,
    Memory,
    MemoryProvenance,
    MemoryRelationship,
    Source,
)


EXPECTED_TABLES = {
    "entities",
    "sources",
    "memories",
    "memory_provenances",
    "memory_relationships",
    "conflict_records",
    "evaluation_runs",
}


def test_settings_provider_resolution(monkeypatch):
    """Auto mode uses fallback without a key and gemini when a key is provided."""
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    settings_no_key = Settings(_env_file=None, llm_provider="auto", gemini_api_key="")
    assert settings_no_key.resolved_llm_provider == "fallback"

    settings_with_key = Settings(_env_file=None, llm_provider="auto", gemini_api_key="test-key-value")
    assert settings_with_key.resolved_llm_provider == "gemini"
    assert settings_no_key.cors_origin_list == [
        "http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000"
    ]


def test_schema_tables_indexes_and_relationships(tmp_path):
    """All 7 tables, key composite indexes, and ORM relationships work on SQLite."""
    db_file = tmp_path / "test_schema.db"
    engine = build_engine(f"sqlite:///{db_file}")
    init_db(engine)

    inspector = sa_inspect(engine)
    assert EXPECTED_TABLES.issubset(set(inspector.get_table_names()))

    memory_indexes = {idx["name"] for idx in inspector.get_indexes("memories")}
    assert "ix_memories_lookup" in memory_indexes
    assert "ix_memories_temporal" in memory_indexes

    rel_indexes = {idx["name"] for idx in inspector.get_indexes("memory_relationships")}
    assert "ix_rel_source" in rel_indexes
    assert "ix_rel_target" in rel_indexes

    conflict_indexes = {idx["name"] for idx in inspector.get_indexes("conflict_records")}
    assert "ix_conflicts_state" in conflict_indexes

    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with Session() as db:
        entity = Entity(
            canonical_name="project_atlas",
            display_name="Project Atlas",
            entity_type=EntityType.PROJECT,
            aliases_json=["Atlas"],
        )
        source = Source(
            source_type=SourceType.USER_STATEMENT,
            source_name="kickoff_notes",
            reliability_score=0.85,
            raw_text="Project Atlas uses Flask.",
            reported_at=datetime(2026, 11, 1, tzinfo=timezone.utc),
        )
        db.add_all([entity, source])
        db.flush()

        mem_old = Memory(
            entity_id=entity.id,
            attribute="backend_framework",
            value="Flask",
            normalized_value="flask",
            summary_text="Project Atlas [scope:default] backend_framework is Flask",
            context_key="scope:default",
            context_json={"project": "project_atlas"},
            valid_from=datetime(2026, 11, 1, tzinfo=timezone.utc),
            valid_to=datetime(2026, 11, 28, tzinfo=timezone.utc),
            temporal_precision=TemporalPrecision.EXACT_DATE,
            status=MemoryStatus.HISTORICAL,
            verification_status=VerificationStatus.CONFIRMED,
            confidence=0.85,
            certainty_level=CertaintyLevel.DEFINITE,
            primary_source_id=source.id,
            evidence_text="Project Atlas uses Flask.",
            extraction_method="manual_test",
        )
        mem_new = Memory(
            entity_id=entity.id,
            attribute="backend_framework",
            value="FastAPI",
            normalized_value="fastapi",
            summary_text="Project Atlas [scope:default] backend_framework is FastAPI",
            context_key="scope:default",
            context_json={"project": "project_atlas"},
            valid_from=datetime(2026, 11, 28, tzinfo=timezone.utc),
            valid_to=None,
            temporal_precision=TemporalPrecision.EXACT_DATE,
            status=MemoryStatus.CURRENT,
            verification_status=VerificationStatus.CONFIRMED,
            confidence=0.90,
            certainty_level=CertaintyLevel.DEFINITE,
            primary_source_id=source.id,
            evidence_text="We migrated Project Atlas from Flask to FastAPI on November 28.",
            extraction_method="manual_test",
        )
        db.add_all([mem_old, mem_new])
        db.flush()

        prov = MemoryProvenance(
            memory_id=mem_new.id,
            source_id=source.id,
            evidence_text=mem_new.evidence_text,
            extraction_method="manual_test",
            extraction_confidence=0.90,
        )
        rel = MemoryRelationship(
            source_memory_id=mem_new.id,
            target_memory_id=mem_old.id,
            relation_type=RelationType.SUPERSEDES,
            metadata_json={"migration_date": "2026-11-28"},
        )
        conflict = ConflictRecord(
            incoming_source_id=source.id,
            incoming_claim_json={"entity": "project_atlas", "attribute": "backend_framework", "value": "FastAPI"},
            existing_memory_id=mem_old.id,
            incoming_memory_id=mem_new.id,
            detected_relationship="VALUE_CHANGE",
            resolution=ResolutionCategory.SUPERSEDE,
            resolution_state=ResolutionState.AUTO_RESOLVED,
            reasoning_summary="Explicit migration superseded Flask with FastAPI.",
            rule_trace_json=["SAME_ENTITY_ATTR_CONTEXT", "HIGH_CERTAINTY_MIGRATION"],
            confidence=0.90,
        )
        db.add_all([prov, rel, conflict])
        db.commit()

        db.refresh(mem_new)
        assert len(mem_new.provenances) == 1
        assert len(mem_new.outgoing_relationships) == 1
        assert mem_new.outgoing_relationships[0].target_memory.value == "Flask"
    engine.dispose()


def test_health_endpoint(tmp_path):
    """FastAPI app serves / and /api/v1/health with database readiness confirmed."""
    db_file = tmp_path / "test_api.db"
    engine = build_engine(f"sqlite:///{db_file}")
    init_db(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    app = create_app(run_init_db=False)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as client:
        root_resp = client.get("/")
        assert root_resp.status_code == 200
        assert root_resp.json()["app"] == "MemoryMesh"

        health_resp = client.get("/api/v1/health")
        assert health_resp.status_code == 200
        payload = health_resp.json()
        assert payload["status"] == "ok"
        assert payload["database"] == "ok"
        assert EXPECTED_TABLES.issubset(set(payload["tables"]))
        assert "gemini_api_key" not in payload

    engine.dispose()


def test_public_deployment_security_guards(tmp_path, monkeypatch):
    """Destructive demo routes respect ADMIN_API_KEY / ALLOW_DESTRUCTIVE_DEMO_ROUTES and AI routes enforce rate limits."""
    from app.core.config import get_settings
    from app.core.security import reset_rate_limiter

    db_file = tmp_path / "test_sec.db"
    engine = build_engine(f"sqlite:///{db_file}")
    init_db(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    app = create_app(run_init_db=False)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    try:
        reset_rate_limiter()
        monkeypatch.setenv("ALLOW_DESTRUCTIVE_DEMO_ROUTES", "false")
        monkeypatch.setenv("ADMIN_API_KEY", "")
        monkeypatch.setenv("LLM_RATE_LIMIT_PER_MINUTE", "2")
        get_settings.cache_clear()

        with TestClient(app) as client:
            blocked_reset = client.post("/api/v1/demo/reset")
            assert blocked_reset.status_code == 403

            # Admin key mode allows access only when X-Admin-Key matches
            monkeypatch.setenv("ALLOW_DESTRUCTIVE_DEMO_ROUTES", "true")
            monkeypatch.setenv("ADMIN_API_KEY", "secret-judge-key")
            get_settings.cache_clear()

            assert client.post("/api/v1/demo/reset").status_code == 403
            assert client.post("/api/v1/demo/reset", headers={"X-Admin-Key": "wrong"}).status_code == 403
            ok_reset = client.post("/api/v1/demo/reset", headers={"X-Admin-Key": "secret-judge-key"})
            assert ok_reset.status_code == 200

            # Rate limiting on AI endpoints (limit = 2/min)
            assert client.post("/api/v1/query", json={"question": "What does Atlas use?"}).status_code == 200
            assert client.post("/api/v1/query", json={"question": "What does Atlas use?"}).status_code == 200
            limited = client.post("/api/v1/query", json={"question": "What does Atlas use?"})
            assert limited.status_code == 429

            # Public demo mode blocks shared DB writes (403) while /health reports safe capability booleans
            monkeypatch.setenv("ADMIN_API_KEY", "")
            monkeypatch.setenv("ALLOW_DESTRUCTIVE_DEMO_ROUTES", "false")
            monkeypatch.setenv("PUBLIC_DEMO_MODE", "true")
            monkeypatch.setenv("TRUST_UNAUTHENTICATED_SOURCE_TYPES", "false")
            monkeypatch.setenv("LLM_RATE_LIMIT_PER_MINUTE", "20")
            get_settings.cache_clear()
            reset_rate_limiter()

            h = client.get("/api/v1/health").json()
            assert h["public_demo_mode"] is True
            assert h["destructive_routes_enabled"] is False
            assert h["mutations_enabled"] is False
            assert h["unauthenticated_source_trust_capped"] is True
            assert client.post("/api/v1/memories/ingest", json={"text": "Atlas uses Go.", "source_type": "official_doc"}).status_code == 403
            assert client.post("/api/v1/conflicts/fake-id/resolve", json={"action": "REJECT_INCOMING", "explanation": "test"}).status_code == 403

            # Unauthenticated source-type elevation is downgraded when trust_unauthenticated_source_types=false
            monkeypatch.setenv("PUBLIC_DEMO_MODE", "false")
            monkeypatch.setenv("TRUST_UNAUTHENTICATED_SOURCE_TYPES", "false")
            get_settings.cache_clear()
            ing = client.post(
                "/api/v1/memories/ingest",
                json={"text": "Project Phoenix uses Starlette.", "source_type": "official_doc", "source_name": "unauth_form"},
            )
            assert ing.status_code == 200
            ing_body = ing.json()
            assert any("downgraded" in n.lower() for n in ing_body["notes"])
            assert ing_body["decisions"][0]["explanation"]["confidence_components"]["source_type"] == "user_statement"
    finally:
        reset_rate_limiter()
        monkeypatch.delenv("ALLOW_DESTRUCTIVE_DEMO_ROUTES", raising=False)
        monkeypatch.delenv("ADMIN_API_KEY", raising=False)
        monkeypatch.delenv("PUBLIC_DEMO_MODE", raising=False)
        monkeypatch.delenv("TRUST_UNAUTHENTICATED_SOURCE_TYPES", raising=False)
        monkeypatch.delenv("LLM_RATE_LIMIT_PER_MINUTE", raising=False)
        get_settings.cache_clear()
        engine.dispose()

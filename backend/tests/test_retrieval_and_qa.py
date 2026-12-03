"""Comprehensive tests for Milestone 3 query understanding, hybrid retrieval, and grounded QA."""

from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.enums import AnswerStatus, QueryIntent, SourceType
from app.database.init_db import init_db
from app.database.session import build_engine, get_db
from app.main import create_app
from app.schemas.memory import IngestRequest
from app.schemas.query import QueryRequest
from app.services.conflict_engine.ingestion import IngestionService
from app.services.extraction.extractor import FactExtractor
from app.services.extraction.fallback_provider import FallbackExtractor
from app.services.retrieval.embedder import Embedder
from app.services.retrieval.qa_synthesizer import GroundedQAService
from app.services.retrieval.query_understanding import QueryUnderstandingService
from app.services.retrieval.retriever import HybridRetriever


FIXED_REF = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)


def _setup_atlas_db(tmp_path, embedding_backend: str = "hash", settings_override: Settings | None = None):
    db_file = tmp_path / "atlas_m3.db"
    engine = build_engine(f"sqlite:///{db_file}")
    init_db(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    cfg = settings_override or Settings(llm_provider="fallback", embedding_backend=embedding_backend)
    embedder = Embedder(model_name="all-MiniLM-L6-v2", backend=embedding_backend)
    ingest_svc = IngestionService(
        extractor=FactExtractor(primary_provider=FallbackExtractor()),
        embedder=embedder,
        settings=cfg,
        clock=lambda: FIXED_REF,
    )
    qa_svc = GroundedQAService(
        parser=QueryUnderstandingService(),
        retriever=HybridRetriever(embedder=embedder, settings=cfg),
        settings=cfg,
    )

    with Session() as db:
        events = [
            ("Project Atlas uses Flask with PostgreSQL.", SourceType.ARCHITECTURE_DECISION, "adr_001"),
            ("On November 28, 2026, Project Atlas migrated from Flask to FastAPI.", SourceType.COMMIT, "commit_20261128"),
            ("The Atlas admin service uses Django.", SourceType.USER_STATEMENT, "eng_standup"),
            ("I think Project Atlas now uses Node.js, but I'm not sure.", SourceType.CHAT, "slack_random"),
        ]
        for text, stype, sname in events:
            ingest_svc.ingest(
                db,
                IngestRequest(
                    text=text,
                    source_type=stype,
                    source_name=sname,
                    reported_at=FIXED_REF,
                    reference_date=FIXED_REF,
                ),
            )
    return engine, Session, ingest_svc, qa_svc


def test_project_atlas_six_evaluation_queries_with_real_embeddings(tmp_path):
    """Run all 6 Project Atlas benchmark queries against real all-MiniLM-L6-v2 embeddings."""
    engine, Session, _, qa = _setup_atlas_db(tmp_path, embedding_backend="sentence_transformers")

    with Session() as db:
        # Query 1: Current state
        q1 = qa.answer_question(db, QueryRequest(question="What framework does Project Atlas currently use?", reference_date=FIXED_REF))
        assert q1.status == AnswerStatus.SUPPORTED
        assert "FastAPI" in q1.answer
        assert any(e.value == "FastAPI" for e in q1.evidence)
        assert "Node.js" in q1.answer  # Discloses unverified Node.js without elevating it
        assert "not confirmed" in q1.answer.lower()

        # Query 2: Historical state
        q2 = qa.answer_question(db, QueryRequest(question="What framework did Atlas use before November 28, 2026?", reference_date=FIXED_REF))
        assert q2.intent == QueryIntent.HISTORICAL_STATE
        assert q2.status == AnswerStatus.SUPPORTED
        assert "Flask" in q2.answer
        assert "2026-11-28" in q2.answer
        assert "FastAPI" not in q2.answer

        # Query 3: Context separation
        q3 = qa.answer_question(db, QueryRequest(question="What framework does the Atlas admin service use?", reference_date=FIXED_REF))
        assert q3.status == AnswerStatus.SUPPORTED
        assert "Django" in q3.answer
        assert q3.evidence[0].context_key == "service:admin_service"

        # Query 4: Uncertain claim
        q4 = qa.answer_question(db, QueryRequest(question="Does Atlas use Node.js?", reference_date=FIXED_REF))
        assert q4.intent == QueryIntent.CONFLICT_STATUS
        assert q4.status == AnswerStatus.UNCERTAIN
        assert "PENDING_REVIEW" in q4.answer or "unverified" in q4.answer.lower()
        assert "FastAPI" in q4.answer

        # Query 5: Migration explanation (reason never stored -> must NOT hallucinate!)
        q5 = qa.answer_question(db, QueryRequest(question="Why did Atlas change frameworks?", reference_date=FIXED_REF))
        assert q5.intent == QueryIntent.EXPLANATION
        assert q5.status == AnswerStatus.UNCERTAIN
        assert "unknown" in q5.answer.lower() or "not recorded" in q5.answer.lower()
        assert len(q5.limitations) >= 1

        # Query 6: Evidence & provenance
        q6 = qa.answer_question(db, QueryRequest(question="What evidence supports the current Atlas framework?", reference_date=FIXED_REF))
        assert q6.intent == QueryIntent.SOURCE_LOOKUP
        assert q6.status == AnswerStatus.SUPPORTED
        assert "FastAPI" in q6.answer
        assert any(s.source_name == "commit_20261128" for s in q6.sources)
        assert q6.evidence[0].memory_id in q6.answer

    engine.dispose()


def test_semantic_paraphrase_missing_entity_and_unsupported_queries(tmp_path):
    """Test paraphrased question matching, missing entities, ambiguous input, and absent values."""
    engine, Session, _, qa = _setup_atlas_db(tmp_path, embedding_backend="sentence_transformers")

    with Session() as db:
        # Semantic paraphrase for database ("persistent datastore")
        q_para = qa.answer_question(db, QueryRequest(question="What persistent datastore does Atlas rely on?", reference_date=FIXED_REF))
        assert q_para.status == AnswerStatus.SUPPORTED
        assert "PostgreSQL" in q_para.answer

        # Missing entity must NOT fall back to Project Atlas
        q_missing = qa.answer_question(db, QueryRequest(question="What framework does Project Phoenix use?", reference_date=FIXED_REF))
        assert q_missing.status == AnswerStatus.NOT_FOUND
        assert q_missing.confidence == 0.0
        assert q_missing.evidence == []

        # Non-existent technology on existing entity
        q_absent = qa.answer_question(db, QueryRequest(question="Does Atlas use Go?", reference_date=FIXED_REF))
        assert q_absent.status == AnswerStatus.NOT_FOUND
        assert "No stored evidence" in q_absent.answer

        # Completely ambiguous query
        q_ambig = qa.answer_question(db, QueryRequest(question="Tell me?", reference_date=FIXED_REF))
        assert q_ambig.status == AnswerStatus.NOT_FOUND

    engine.dispose()


def test_multiple_valid_contexts_ambiguous_vs_scoped(tmp_path):
    """When sub-contexts exist without a default scope, unscoped query asks clarification while scoped query succeeds."""
    db_file = tmp_path / "multi_ctx.db"
    engine = build_engine(f"sqlite:///{db_file}")
    init_db(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    cfg = Settings(llm_provider="fallback", embedding_backend="hash")
    embedder = Embedder(backend="hash")
    ingest_svc = IngestionService(
        extractor=FactExtractor(primary_provider=FallbackExtractor()),
        embedder=embedder,
        settings=cfg,
        clock=lambda: FIXED_REF,
    )
    qa = GroundedQAService(
        parser=QueryUnderstandingService(),
        retriever=HybridRetriever(embedder=embedder, settings=cfg),
        settings=cfg,
    )

    with Session() as db:
        ingest_svc.ingest(
            db,
            IngestRequest(text="Project Phoenix uses SQLite on staging.", source_name="s1", reference_date=FIXED_REF),
        )
        ingest_svc.ingest(
            db,
            IngestRequest(text="Project Phoenix uses PostgreSQL in production.", source_name="s2", reference_date=FIXED_REF),
        )

        # Unscoped -> AMBIGUOUS_CONTEXT presenting both separately
        q_unscoped = qa.answer_question(db, QueryRequest(question="What database does Project Phoenix use?", reference_date=FIXED_REF))
        assert q_unscoped.status == AnswerStatus.AMBIGUOUS_CONTEXT
        assert "SQLite" in q_unscoped.answer
        assert "PostgreSQL" in q_unscoped.answer

        # Scoped via question or context payload -> SUPPORTED
        q_scoped = qa.answer_question(
            db,
            QueryRequest(
                question="What database does Project Phoenix use?",
                context={"environment": "staging"},
                reference_date=FIXED_REF,
            ),
        )
        assert q_scoped.status == AnswerStatus.SUPPORTED
        assert "SQLite" in q_scoped.answer
        assert "PostgreSQL" not in q_scoped.answer

    engine.dispose()


def test_historical_ranges_future_dates_conflicts_and_ranking(tmp_path):
    """Verify bounded 2024 historical lookup, out-of-range early date, future date limitation, and reliability ranking."""
    engine, Session, ingest_svc, qa = _setup_atlas_db(tmp_path, embedding_backend="hash")

    with Session() as db:
        # Add bounded 2024-2025 historical framework
        ingest_svc.ingest(
            db,
            IngestRequest(
                text="Project Atlas used Bottle from 2024 to 2025.",
                source_type=SourceType.OFFICIAL_DOC,
                source_name="legacy_doc",
                reference_date=FIXED_REF,
            ),
        )
        # Add a confident contradiction on database -> CONTRADICT
        ingest_svc.ingest(
            db,
            IngestRequest(
                text="Project Atlas uses MySQL.",
                source_type=SourceType.USER_STATEMENT,
                source_name="peer_claim",
                reference_date=FIXED_REF,
            ),
        )

        # Point-in-time query in 2024 should return Bottle
        q_2024 = qa.answer_question(
            db,
            QueryRequest(
                question="What framework did Atlas use?",
                as_of=datetime(2024, 6, 15, tzinfo=timezone.utc),
                reference_date=FIXED_REF,
            ),
        )
        assert q_2024.status == AnswerStatus.SUPPORTED
        assert "Bottle" in q_2024.answer

        # Future date query (2030) must NOT fabricate certainty
        q_future = qa.answer_question(
            db,
            QueryRequest(
                question="What framework does Atlas use?",
                as_of=datetime(2030, 1, 1, tzinfo=timezone.utc),
                reference_date=FIXED_REF,
            ),
        )
        assert q_future.status == AnswerStatus.UNCERTAIN
        assert any("future" in lim.lower() for lim in q_future.limitations)

        # Conflicting database query discloses MySQL DISPUTED while returning PostgreSQL
        q_db = qa.answer_question(db, QueryRequest(question="What database does Atlas use?", reference_date=FIXED_REF))
        assert "PostgreSQL" in q_db.answer
        assert "MySQL" in q_db.answer
        assert any(m.value == "PostgreSQL" for m in q_db.evidence)
        assert q_db.evidence[0].score_breakdown.source_reliability >= 0.90

    engine.dispose()


def test_gemini_qa_formulation_and_http_query_endpoint(tmp_path):
    """Test POST /api/v1/query HTTP validation, invalid date 422, and Gemini fallback when malformed."""
    engine, Session, _, qa = _setup_atlas_db(tmp_path, embedding_backend="hash")

    # Mock Gemini returning broken JSON during phrasing -> cleanly falls back to deterministic grounded answer
    class BrokenQAModels:
        def generate_content(self, **_kwargs):
            return SimpleNamespace(text="not-json")

    gemini_cfg = Settings(llm_provider="gemini", gemini_api_key="fake", embedding_backend="hash")
    gemini_qa = GroundedQAService(
        parser=QueryUnderstandingService(),
        retriever=HybridRetriever(embedder=Embedder(backend="hash"), settings=gemini_cfg),
        settings=gemini_cfg,
        gemini_client=SimpleNamespace(models=BrokenQAModels()),
    )
    with Session() as db:
        ans = gemini_qa.answer_question(db, QueryRequest(question="What framework does Project Atlas currently use?", reference_date=FIXED_REF))
        assert ans.status == AnswerStatus.SUPPORTED
        assert "FastAPI" in ans.answer

    # Test HTTP endpoint
    app = create_app(run_init_db=False)
    from app.api.routes.query import get_qa_service

    def override_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_qa_service] = lambda: qa

    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/query",
            json={"question": "What framework does Project Atlas currently use?", "reference_date": FIXED_REF.isoformat()},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "SUPPORTED"
        assert "FastAPI" in data["answer"]

        bad_date = client.post(
            "/api/v1/query",
            json={"question": "What framework does Atlas use?", "as_of": "not-a-valid-date"},
        )
        assert bad_date.status_code == 422

    engine.dispose()


def test_unsupported_attribute_gating_and_paraphrase_preservation(tmp_path):
    """Attribute-aware gating blocks unrelated entity facts on unsupported attributes while keeping broad/paraphrase queries."""
    db_file = tmp_path / "attr_gate.db"
    engine = build_engine(f"sqlite:///{db_file}")
    init_db(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    cfg = Settings(llm_provider="fallback", embedding_backend="sentence_transformers")
    embedder = Embedder(model_name="all-MiniLM-L6-v2", backend="sentence_transformers")
    ingest_svc = IngestionService(
        extractor=FactExtractor(primary_provider=FallbackExtractor()),
        embedder=embedder,
        settings=cfg,
        clock=lambda: FIXED_REF,
    )
    qa = GroundedQAService(
        parser=QueryUnderstandingService(),
        retriever=HybridRetriever(embedder=embedder, settings=cfg),
        settings=cfg,
    )

    with Session() as db:
        ingest_svc.ingest(
            db,
            IngestRequest(
                text="Vanguard uses FastAPI with PostgreSQL. Vanguard is deployed on Render.",
                source_type=SourceType.OFFICIAL_DOC,
                source_name="vanguard_spec",
                reference_date=FIXED_REF,
            ),
        )

        # Unsupported specific attribute must NOT return FastAPI, PostgreSQL, or Render
        q_broker = qa.answer_question(
            db,
            QueryRequest(question="What message broker does Vanguard use?", reference_date=FIXED_REF),
        )
        assert q_broker.status == AnswerStatus.NOT_FOUND
        assert q_broker.evidence == []

        q_k8s = qa.answer_question(
            db,
            QueryRequest(question="What Kubernetes version does Vanguard use?", reference_date=FIXED_REF),
        )
        assert q_k8s.status == AnswerStatus.NOT_FOUND
        assert "Render" not in q_k8s.answer

        # Legitimate paraphrase and broad entity lookup must still work
        q_para = qa.answer_question(
            db,
            QueryRequest(question="What persistent storage does Vanguard rely on?", reference_date=FIXED_REF),
        )
        assert q_para.status == AnswerStatus.SUPPORTED
        assert "PostgreSQL" in q_para.answer

        q_broad = qa.answer_question(
            db,
            QueryRequest(question="What does Vanguard use?", reference_date=FIXED_REF),
        )
        assert q_broad.status == AnswerStatus.SUPPORTED
        assert len(q_broad.evidence) >= 1

    engine.dispose()


def test_historical_before_date_vs_exact_as_of_and_previous_value(tmp_path):
    """Distinguish BEFORE <date> vs AS_OF instant, materialize migration previous_value without fabricating start dates, and return UNCERTAIN when incomplete."""
    db_file = tmp_path / "hist_reason.db"
    engine = build_engine(f"sqlite:///{db_file}")
    init_db(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    cfg = Settings(llm_provider="fallback", embedding_backend="hash")
    embedder = Embedder(backend="hash")
    ingest_svc = IngestionService(
        extractor=FactExtractor(primary_provider=FallbackExtractor()),
        embedder=embedder,
        settings=cfg,
        clock=lambda: FIXED_REF,
    )
    qa = GroundedQAService(
        parser=QueryUnderstandingService(),
        retriever=HybridRetriever(embedder=embedder, settings=cfg),
        settings=cfg,
    )

    with Session() as db:
        # Out-of-order migration (no prior Tornado statement) followed by disjoint 2018-2020 record
        ingest_svc.ingest(
            db,
            IngestRequest(
                text="On November 20, 2026, Borealis migrated from Tornado to Litestar.",
                source_type=SourceType.COMMIT,
                source_name="bor_mig",
                reference_date=FIXED_REF,
            ),
        )
        ingest_svc.ingest(
            db,
            IngestRequest(
                text="Borealis used Bottle from 2018 to 2020.",
                source_type=SourceType.OFFICIAL_DOC,
                source_name="bor_old",
                reference_date=FIXED_REF,
            ),
        )

        # BEFORE transition date returns preserved pre-transition Tornado + disjoint Bottle, excluding Litestar
        q_before = qa.answer_question(
            db,
            QueryRequest(question="What framework did Borealis use before November 20, 2026?", reference_date=FIXED_REF),
        )
        assert q_before.status == AnswerStatus.SUPPORTED
        assert "Tornado" in q_before.answer
        assert "Bottle" in q_before.answer
        assert "Litestar" not in q_before.answer

        # Exact AS_OF within bounded 2018-2020 range returns Bottle cleanly
        q_exact_2019 = qa.answer_question(
            db,
            QueryRequest(
                question="What framework did Borealis use?",
                as_of=datetime(2019, 7, 15, tzinfo=timezone.utc),
                reference_date=FIXED_REF,
            ),
        )
        assert q_exact_2019.status == AnswerStatus.SUPPORTED
        assert "Bottle" in q_exact_2019.answer
        assert "Litestar" not in q_exact_2019.answer

        # Exact AS_OF in the 2023 gap (where only Tornado with valid_from=None matches) must return UNCERTAIN, not fabricate start date
        q_gap_2023 = qa.answer_question(
            db,
            QueryRequest(
                question="What framework did Borealis use?",
                as_of=datetime(2023, 6, 1, tzinfo=timezone.utc),
                reference_date=FIXED_REF,
            ),
        )
        assert q_gap_2023.status == AnswerStatus.UNCERTAIN
        assert "unknown" in q_gap_2023.answer.lower() or "start date" in q_gap_2023.answer.lower()

    engine.dispose()


def test_citation_integrity_and_unbacked_uuid_stripping(tmp_path):
    """Every [uuid] cited in the answer exists in returned evidence, including coexisting context memories, and fake UUIDs are stripped."""
    import re
    engine, Session, _, qa = _setup_atlas_db(tmp_path, embedding_backend="hash")
    with Session() as db:
        # Simulate Gemini returning a response that cites BOTH primary FastAPI and coexisting Django + a bogus non-existent UUID
        atlas_mems = qa._retriever.retrieve(
            db,
            QueryRequest(question="What framework does Project Atlas currently use?", reference_date=FIXED_REF),
            qa._parser.interpret(QueryRequest(question="What framework does Project Atlas currently use?", reference_date=FIXED_REF), db),
        )
        fastapi_id = atlas_mems.primary_memories[0].memory_id
        django_id = atlas_mems.other_context_memories[0].memory_id
        fake_uuid = "11111111-2222-3333-4444-555555555555"

        class MockCitedModels:
            def generate_content(self, **_kwargs):
                return SimpleNamespace(
                    text=(
                        f'{{"answer": "Project Atlas uses FastAPI [{fastapi_id}], admin service uses Django [{django_id}], '
                        f'and bogus [{fake_uuid}].", "reasoning_summary": "Grounded test"}}'
                    )
                )

        gemini_cfg = Settings(llm_provider="gemini", gemini_api_key="fake", embedding_backend="hash")
        gemini_qa = GroundedQAService(
            parser=QueryUnderstandingService(),
            retriever=HybridRetriever(embedder=Embedder(backend="hash"), settings=gemini_cfg),
            settings=gemini_cfg,
            gemini_client=SimpleNamespace(models=MockCitedModels()),
        )
        resp = gemini_qa.answer_question(
            db,
            QueryRequest(question="What framework does Project Atlas currently use?", reference_date=FIXED_REF),
        )
        returned_ids = {e.memory_id for e in resp.evidence}
        cited_ids = re.findall(r"\[([0-9a-f-]{36})\]", resp.answer, re.I)
        assert fastapi_id in returned_ids and fastapi_id in cited_ids
        assert django_id in returned_ids and django_id in cited_ids
        assert fake_uuid not in resp.answer
        assert set(cited_ids).issubset(returned_ids)

    engine.dispose()


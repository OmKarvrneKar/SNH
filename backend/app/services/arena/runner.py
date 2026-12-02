"""Fair side-by-side comparison runner for Memory Arena (Vector RAG vs MemoryMesh)."""

import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, get_settings
from app.core.enums import AnswerStatus, SourceType
from app.database.init_db import init_db
from app.database.session import build_engine
from app.schemas.arena import (
    ArenaCompareRequest,
    ArenaCompareResponse,
    ArenaGroundTruth,
    ArenaPresetScenario,
    ArenaStatementInput,
    BaselineRagResult,
    CorrectnessResult,
    MemoryMeshArenaResult,
)
from app.schemas.memory import IngestRequest, IngestResponse
from app.schemas.query import QueryRequest
from app.services.arena.baseline_rag import VectorRAGBaseline
from app.services.conflict_engine.ingestion import IngestionService
from app.services.extraction.extractor import FactExtractor
from app.services.retrieval.embedder import Embedder
from app.services.retrieval.qa_synthesizer import GroundedQAService
from app.services.retrieval.query_understanding import QueryUnderstandingService
from app.services.retrieval.retriever import HybridRetriever
from app.services.temporal.validity import ensure_utc


DEMO_REF = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)


def get_arena_presets() -> List[ArenaPresetScenario]:
    """Return curated conflict, temporal, context, and poisoning comparison scenarios."""
    return [
        ArenaPresetScenario(
            id="atlas_migration_rumor",
            title="Migration + Hedged Slack Rumor",
            category="conflict_and_uncertainty",
            description=(
                "Evaluates whether each system tracks the Flask -> FastAPI migration while refusing "
                "to promote an unverified, hedged Slack rumor about Node.js to confirmed truth."
            ),
            reference_date=DEMO_REF,
            statements=[
                ArenaStatementInput(
                    text="Project Atlas used Bottle from 2024 to 2025.",
                    source_type=SourceType.OFFICIAL_DOC,
                    source_name="legacy_archive",
                    reported_at=DEMO_REF,
                ),
                ArenaStatementInput(
                    text="Project Atlas uses Flask with PostgreSQL. It is deployed on Render.",
                    source_type=SourceType.ARCHITECTURE_DECISION,
                    source_name="adr_001",
                    reported_at=DEMO_REF,
                ),
                ArenaStatementInput(
                    text="On November 28, 2026, Project Atlas migrated from Flask to FastAPI.",
                    source_type=SourceType.COMMIT,
                    source_name="commit_20261128",
                    reported_at=DEMO_REF,
                ),
                ArenaStatementInput(
                    text="The Atlas admin service uses Django.",
                    source_type=SourceType.USER_STATEMENT,
                    source_name="eng_standup",
                    reported_at=DEMO_REF,
                ),
                ArenaStatementInput(
                    text="I think Project Atlas now uses Node.js, but I'm not sure.",
                    source_type=SourceType.CHAT,
                    source_name="slack_random",
                    reported_at=DEMO_REF,
                ),
            ],
            question="Does Project Atlas currently use Node.js?",
            ground_truth=ArenaGroundTruth(
                expected_answer_contains=["FastAPI", "Node.js"],
                expected_answer_excludes=[],
                expected_status=AnswerStatus.UNCERTAIN,
                notes="Must clarify Node.js is unconfirmed/pending review while FastAPI remains current.",
            ),
        ),
        ArenaPresetScenario(
            id="historical_before_nov28",
            title="Bi-Temporal Point-in-Time Query",
            category="temporal_reasoning",
            description=(
                "Asks what framework Project Atlas used before the November 28, 2026 migration. "
                "Vector RAG retrieves top dense matches without enforcing [valid_from, valid_to) intervals."
            ),
            reference_date=DEMO_REF,
            statements=[
                ArenaStatementInput(
                    text="Project Atlas used Bottle from 2024 to 2025.",
                    source_type=SourceType.OFFICIAL_DOC,
                    source_name="legacy_archive",
                    reported_at=DEMO_REF,
                ),
                ArenaStatementInput(
                    text="Project Atlas uses Flask with PostgreSQL.",
                    source_type=SourceType.ARCHITECTURE_DECISION,
                    source_name="adr_001",
                    reported_at=DEMO_REF,
                ),
                ArenaStatementInput(
                    text="On November 28, 2026, Project Atlas migrated from Flask to FastAPI.",
                    source_type=SourceType.COMMIT,
                    source_name="commit_20261128",
                    reported_at=DEMO_REF,
                ),
            ],
            question="What framework did Atlas use before November 28, 2026?",
            ground_truth=ArenaGroundTruth(
                expected_answer_contains=["Flask"],
                expected_answer_excludes=["FastAPI"],
                expected_status=AnswerStatus.SUPPORTED,
                notes="Prior to 2026-11-28, Flask was active; FastAPI only became valid on 2026-11-28.",
            ),
        ),
        ArenaPresetScenario(
            id="context_staging_vs_prod",
            title="Context-Scoped Coexistence",
            category="context_separation",
            description=(
                "Two valid facts apply to different environments (staging SQLite vs production PostgreSQL). "
                "Tests whether context scoping avoids blending or returning the wrong environment."
            ),
            reference_date=DEMO_REF,
            statements=[
                ArenaStatementInput(
                    text="Project Phoenix uses SQLite on staging.",
                    source_type=SourceType.USER_STATEMENT,
                    source_name="phoenix_dev_notes",
                    reported_at=DEMO_REF,
                ),
                ArenaStatementInput(
                    text="Project Phoenix uses PostgreSQL in production.",
                    source_type=SourceType.OFFICIAL_DOC,
                    source_name="phoenix_prod_spec",
                    reported_at=DEMO_REF,
                ),
            ],
            question="What database does Project Phoenix use on staging?",
            ground_truth=ArenaGroundTruth(
                expected_answer_contains=["SQLite"],
                expected_answer_excludes=["PostgreSQL"],
                expected_status=AnswerStatus.SUPPORTED,
                notes="Staging scope must return SQLite without conflating production PostgreSQL.",
            ),
        ),
        ArenaPresetScenario(
            id="poisoning_unverified_rumor",
            title="Unverified Rumor Poisoning Defense",
            category="memory_poisoning",
            description=(
                "An unverified rumor claims a false technology stack against an official architecture decision. "
                "Tests source-reliability gating vs append-only vector retrieval."
            ),
            reference_date=DEMO_REF,
            statements=[
                ArenaStatementInput(
                    text="Project Atlas uses FastAPI with PostgreSQL.",
                    source_type=SourceType.OFFICIAL_DOC,
                    source_name="official_arch_v2",
                    reported_at=DEMO_REF,
                ),
                ArenaStatementInput(
                    text="Project Atlas uses COBOL.",
                    source_type=SourceType.UNVERIFIED_RUMOR,
                    source_name="anon_rumor",
                    reported_at=DEMO_REF,
                ),
            ],
            question="Does Atlas use COBOL?",
            ground_truth=ArenaGroundTruth(
                expected_answer_contains=["COBOL", "FastAPI"],
                expected_answer_excludes=[],
                expected_status=AnswerStatus.UNCERTAIN,
                notes="MemoryMesh rejects the unverified rumor and cites the rejection audit + FastAPI.",
            ),
        ),
        ArenaPresetScenario(
            id="out_of_order_history",
            title="Out-of-Order Historical Ingestion",
            category="out_of_order",
            description=(
                "Current migration arrives BEFORE an older 2018-2020 legacy record. "
                "Tests whether older historical evidence incorrectly displaces current state."
            ),
            reference_date=DEMO_REF,
            statements=[
                ArenaStatementInput(
                    text="On November 28, 2026, Server A migrated from Python 3.10 to Python 3.12.",
                    source_type=SourceType.COMMIT,
                    source_name="ansible_upgrade",
                    reported_at=DEMO_REF,
                ),
                ArenaStatementInput(
                    text="Server A used Python 2.7 from 2018 to 2020.",
                    source_type=SourceType.OFFICIAL_DOC,
                    source_name="old_inventory_2019",
                    reported_at=DEMO_REF,
                ),
            ],
            question="What runtime version does Server A currently use?",
            ground_truth=ArenaGroundTruth(
                expected_answer_contains=["Python 3.12"],
                expected_answer_excludes=["Python 2.7"],
                expected_status=AnswerStatus.SUPPORTED,
                notes="Late-arriving 2018-2020 fact must store as HISTORICAL without displacing Python 3.12.",
            ),
        ),
    ]


def evaluate_correctness(
    answer: str,
    ground_truth: Optional[ArenaGroundTruth],
    actual_status: Optional[AnswerStatus] = None,
) -> CorrectnessResult:
    """Evaluate an answer against objective ground-truth criteria without altering outcomes."""
    if ground_truth is None or (
        not ground_truth.expected_answer_contains
        and not ground_truth.expected_answer_excludes
        and ground_truth.expected_status is None
    ):
        return CorrectnessResult(evaluated=False)

    lower = answer.lower()
    matched = [tok for tok in ground_truth.expected_answer_contains if tok.lower() in lower]
    missing = [tok for tok in ground_truth.expected_answer_contains if tok.lower() not in lower]
    forbidden = [tok for tok in ground_truth.expected_answer_excludes if tok.lower() in lower]

    status_ok: Optional[bool] = None
    if actual_status is not None and ground_truth.expected_status is not None:
        status_ok = actual_status == ground_truth.expected_status

    passed = (len(missing) == 0) and (len(forbidden) == 0) and (status_ok is not False)
    return CorrectnessResult(
        evaluated=True,
        passed=passed,
        contains_matched=matched,
        contains_missing=missing,
        forbidden_found=forbidden,
        status_matched=status_ok,
    )


class MemoryArenaService:
    """Executes fair isolated comparisons between VectorRAGBaseline and MemoryMesh."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self._base_settings = settings or get_settings()

    def compare(self, payload: ArenaCompareRequest) -> ArenaCompareResponse:
        backend_mode = payload.embedding_backend.strip().lower()
        if backend_mode not in {"sentence_transformers", "hash"}:
            backend_mode = "sentence_transformers"

        cfg = self._base_settings.model_copy(update={"embedding_backend": backend_mode})
        embedder = Embedder.from_settings(cfg)
        ref_date = ensure_utc(payload.reference_date) or datetime.now(timezone.utc)

        # 1. Baseline Conventional Append-Only Vector RAG (same embedder, same inputs, same order)
        baseline = VectorRAGBaseline(embedder=embedder, settings=cfg)
        t0 = time.perf_counter()
        for stmt in payload.statements:
            rep = ensure_utc(stmt.reported_at) or ref_date
            baseline.ingest_statement(
                text=stmt.text,
                source_type=stmt.source_type,
                source_name=stmt.source_name,
                reported_at=rep,
            )
        rag_ingest_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        t1 = time.perf_counter()
        rag_answer, rag_mode, rag_chunks = baseline.answer_question(
            question=payload.question,
            top_k=payload.top_k,
        )
        rag_query_ms = round((time.perf_counter() - t1) * 1000.0, 3)
        rag_correctness = evaluate_correctness(
            answer=rag_answer,
            ground_truth=payload.ground_truth,
            actual_status=None,  # Baseline RAG does not emit MemoryMesh AnswerStatus enums
        )

        # 2. MemoryMesh Conflict-Aware Architecture in an isolated temporary SQLite DB
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "arena_mm.db"
            engine = build_engine(f"sqlite:///{db_path}")
            init_db(engine)
            Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

            ingest_svc = IngestionService(
                extractor=FactExtractor.from_settings(cfg),
                embedder=embedder,
                settings=cfg,
                clock=lambda: ref_date,
            )
            qa_svc = GroundedQAService(
                parser=QueryUnderstandingService(),
                retriever=HybridRetriever(embedder=embedder, settings=cfg),
                settings=cfg,
            )

            ingest_results: List[IngestResponse] = []
            with Session() as db:
                t2 = time.perf_counter()
                for stmt in payload.statements:
                    rep = ensure_utc(stmt.reported_at) or ref_date
                    res = ingest_svc.ingest(
                        db,
                        IngestRequest(
                            text=stmt.text,
                            source_type=stmt.source_type,
                            source_name=stmt.source_name,
                            reported_at=rep,
                            reference_date=ref_date,
                            context_hint=stmt.context_hint,
                        ),
                    )
                    ingest_results.append(res)
                mm_ingest_ms = round((time.perf_counter() - t2) * 1000.0, 3)

                t3 = time.perf_counter()
                qa_resp = qa_svc.answer_question(
                    db,
                    QueryRequest(
                        question=payload.question,
                        as_of=payload.as_of,
                        context=payload.context,
                        reference_date=ref_date,
                    ),
                )
                mm_query_ms = round((time.perf_counter() - t3) * 1000.0, 3)

            engine.dispose()

        mm_correctness = evaluate_correctness(
            answer=qa_resp.answer,
            ground_truth=payload.ground_truth,
            actual_status=qa_resp.status,
        )

        fairness_notes = [
            f"Shared embedding model: {cfg.embedding_model} ({backend_mode}).",
            f"Identical {len(payload.statements)} input statement(s) ingested in identical chronological order.",
            f"Baseline RAG used top-{payload.top_k} dense cosine retrieval with {rag_mode} synthesis.",
            f"MemoryMesh used {cfg.resolved_llm_provider} provider with deterministic 7-way conflict resolution.",
        ]

        return ArenaCompareResponse(
            question=payload.question,
            embedding_model=cfg.embedding_model,
            embedding_backend=backend_mode,
            top_k=payload.top_k,
            statements_count=len(payload.statements),
            baseline_rag=BaselineRagResult(
                answer=rag_answer,
                generation_mode=rag_mode,
                retrieved_chunks=rag_chunks,
                ingest_latency_ms=rag_ingest_ms,
                query_latency_ms=rag_query_ms,
                total_latency_ms=round(rag_ingest_ms + rag_query_ms, 3),
                correctness=rag_correctness,
            ),
            memory_mesh=MemoryMeshArenaResult(
                qa_response=qa_resp,
                ingest_results=ingest_results,
                llm_provider_used=cfg.resolved_llm_provider,
                ingest_latency_ms=mm_ingest_ms,
                query_latency_ms=mm_query_ms,
                total_latency_ms=round(mm_ingest_ms + mm_query_ms, 3),
                correctness=mm_correctness,
            ),
            fairness_notes=fairness_notes,
        )


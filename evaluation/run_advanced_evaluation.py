"""Advanced held-out benchmark comparing MemoryMesh vs Conventional Vector RAG across 72 cases."""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings, get_settings
from app.core.enums import SourceType
from app.database.init_db import init_db
from app.database.session import build_engine
from app.schemas.memory import IngestRequest
from app.schemas.query import QueryRequest
from app.services.arena.baseline_rag import VectorRAGBaseline
from app.services.conflict_engine.ingestion import IngestionService
from app.services.extraction.extractor import FactExtractor
from app.services.extraction.fallback_provider import FallbackExtractor
from app.services.retrieval.embedder import Embedder
from app.services.retrieval.qa_synthesizer import GroundedQAService
from app.services.retrieval.query_understanding import QueryUnderstandingService
from app.services.retrieval.retriever import HybridRetriever


DEFAULT_HELDOUT_PATH = Path(__file__).resolve().parent / "heldout_benchmark.json"
RESULTS_DIR = Path(__file__).resolve().parent / "results"


def _percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil(pct * len(ordered)) - 1))
    return round(ordered[idx], 3)


def run_advanced_evaluation(
    dataset_path: Path = DEFAULT_HELDOUT_PATH,
    embedding_backend: str = "sentence_transformers",
    llm_mode: str = "fallback",
    save_report: bool = False,
) -> Dict[str, Any]:
    """
    Execute the held-out benchmark on isolated per-scenario databases for both
    MemoryMesh and Conventional Vector RAG, reporting real metrics and failures.
    """
    raw = json.loads(dataset_path.read_text(encoding="utf-8"))
    ref_date = datetime.fromisoformat(raw["reference_date"].replace("Z", "+00:00"))
    runtime_cfg = get_settings()

    if llm_mode == "gemini" and not runtime_cfg.gemini_api_key.strip():
        return {
            "dataset_version": raw["dataset_version"],
            "llm_mode": "gemini",
            "status": "skipped_no_credentials",
            "reason": "GEMINI_API_KEY is not configured; live Gemini evaluation skipped.",
        }

    settings = runtime_cfg.model_copy(
        update={"llm_provider": llm_mode, "embedding_backend": embedding_backend}
    )
    embedder = Embedder(model_name=settings.embedding_model, backend=embedding_backend)

    mm_results: List[Dict[str, Any]] = []
    rag_results: List[Dict[str, Any]] = []
    mm_latencies: List[float] = []
    rag_latencies: List[float] = []
    mm_precisions: List[float] = []
    mm_recalls: List[float] = []

    cat_totals: Dict[str, int] = {}
    mm_cat_passes: Dict[str, int] = {}
    rag_cat_passes: Dict[str, int] = {}

    mm_stale_errors = 0
    rag_stale_errors = 0
    prov_checked = 0
    prov_passed = 0

    mm_status_passes = 0
    mm_answer_passes = 0
    rag_answer_passes = 0

    for scenario in raw["scenarios"]:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_file = Path(tmp_dir) / f"{scenario['scenario_id']}.db"
            engine = build_engine(f"sqlite:///{db_file}")
            init_db(engine)
            Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

            extractor = (
                FactExtractor.from_settings(settings)
                if llm_mode == "gemini"
                else FactExtractor(primary_provider=FallbackExtractor())
            )
            ingest_svc = IngestionService(
                extractor=extractor,
                embedder=embedder,
                settings=settings,
                clock=lambda: ref_date,
            )
            qa_svc = GroundedQAService(
                parser=QueryUnderstandingService(),
                retriever=HybridRetriever(embedder=embedder, settings=settings),
                settings=settings,
            )
            rag_baseline = VectorRAGBaseline(embedder=embedder, settings=settings)

            with Session() as db:
                for ev in scenario["events"]:
                    stype = SourceType(ev["source_type"])
                    ingest_svc.ingest(
                        db,
                        IngestRequest(
                            text=ev["text"],
                            source_type=stype,
                            source_name=ev["source_name"],
                            reported_at=ref_date,
                            reference_date=ref_date,
                        ),
                    )
                    rag_baseline.ingest_statement(
                        text=ev["text"],
                        source_type=stype,
                        source_name=ev["source_name"],
                        reported_at=ref_date,
                    )

                for case in scenario["cases"]:
                    as_of_dt: Optional[datetime] = None
                    if case.get("as_of"):
                        as_of_dt = datetime.fromisoformat(case["as_of"].replace("Z", "+00:00"))

                    # MemoryMesh query
                    t0 = time.perf_counter()
                    mm_resp = qa_svc.answer_question(
                        db,
                        QueryRequest(
                            question=case["question"],
                            as_of=as_of_dt,
                            reference_date=ref_date,
                        ),
                    )
                    mm_ms = round((time.perf_counter() - t0) * 1000.0, 3)
                    mm_latencies.append(mm_ms)

                    mm_lower = mm_resp.answer.lower()
                    mm_status_ok = mm_resp.status.value == case["expected_status"]
                    if mm_status_ok:
                        mm_status_passes += 1
                    fact_tokens = case.get("expected_fact_contains") or case["expected_answer_contains"]
                    mm_contains_ok = all(tok.lower() in mm_lower for tok in case["expected_answer_contains"])
                    mm_excludes_hits = [tok for tok in case["expected_answer_excludes"] if tok.lower() in mm_lower]
                    mm_excludes_ok = len(mm_excludes_hits) == 0
                    if mm_excludes_hits:
                        mm_stale_errors += 1
                    if all(tok.lower() in mm_lower for tok in fact_tokens) and mm_excludes_ok:
                        mm_answer_passes += 1

                    expected_vals = set(case["expected_evidence_values"])
                    retrieved_vals = {e.value for e in mm_resp.evidence}
                    if expected_vals:
                        tp = len(expected_vals & retrieved_vals)
                        prec = tp / len(retrieved_vals) if retrieved_vals else 0.0
                        rec = tp / len(expected_vals)
                    else:
                        prec = 1.0 if not retrieved_vals else 0.0
                        rec = 1.0
                    mm_precisions.append(prec)
                    mm_recalls.append(rec)

                    prov_ok = True
                    if case["require_sources"]:
                        prov_checked += 1
                        has_mem_ref = any(e.memory_id in mm_resp.answer for e in mm_resp.evidence)
                        has_src = len(mm_resp.sources) > 0
                        prov_ok = has_mem_ref and has_src
                        if prov_ok:
                            prov_passed += 1

                    mm_passed = mm_status_ok and mm_contains_ok and mm_excludes_ok and (rec == 1.0) and prov_ok

                    # Conventional Vector RAG query (fair top-k=4 comparison, scored ONLY on factual correctness, never MemoryMesh status enums)
                    t1 = time.perf_counter()
                    rag_ans, rag_mode, rag_chunks = rag_baseline.answer_question(
                        question=case["question"],
                        top_k=4,
                    )
                    rag_ms = round((time.perf_counter() - t1) * 1000.0, 3)
                    rag_latencies.append(rag_ms)

                    rag_lower = rag_ans.lower()
                    # Strip MemoryMesh-specific enum tokens when evaluating Baseline RAG fairness
                    mm_only_enums = {"PENDING_REVIEW", "NEEDS_REVIEW", "DISPUTED", "REJECT", "HISTORICAL", "CURRENT"}
                    rag_fact_tokens = [t for t in fact_tokens if t not in mm_only_enums]
                    rag_contains_ok = all(tok.lower() in rag_lower for tok in rag_fact_tokens)
                    rag_excludes_hits = [tok for tok in case["expected_answer_excludes"] if tok.lower() in rag_lower]
                    rag_excludes_ok = len(rag_excludes_hits) == 0
                    if rag_excludes_hits:
                        rag_stale_errors += 1
                    rag_passed = rag_contains_ok and rag_excludes_ok
                    if rag_passed:
                        rag_answer_passes += 1

                    cat = case["category"]
                    cat_totals[cat] = cat_totals.get(cat, 0) + 1
                    mm_cat_passes[cat] = mm_cat_passes.get(cat, 0) + (1 if mm_passed else 0)
                    rag_cat_passes[cat] = rag_cat_passes.get(cat, 0) + (1 if rag_passed else 0)

                    mm_results.append(
                        {
                            "id": case["id"],
                            "scenario_id": scenario["scenario_id"],
                            "category": cat,
                            "question": case["question"],
                            "passed": mm_passed,
                            "rag_passed": rag_passed,
                            "expected_status": case["expected_status"],
                            "actual_status": mm_resp.status.value,
                            "expected_evidence": sorted(expected_vals),
                            "retrieved_evidence": sorted(retrieved_vals),
                            "precision": round(prec, 4),
                            "recall": round(rec, 4),
                            "provenance_ok": prov_ok,
                            "stale_terms_leaked": mm_excludes_hits,
                            "rag_stale_terms_leaked": rag_excludes_hits,
                            "latency_ms": mm_ms,
                            "rag_latency_ms": rag_ms,
                            "actual_answer": mm_resp.answer,
                            "rag_answer": rag_ans,
                        }
                    )
                    rag_results.append({"id": case["id"], "passed": rag_passed, "mode": rag_mode, "chunks": len(rag_chunks)})

            engine.dispose()

    total = len(mm_results)
    mm_passed_cnt = sum(1 for r in mm_results if r["passed"])
    rag_passed_cnt = sum(1 for r in rag_results if r["passed"])

    def _cat_acc(counts: Dict[str, int], names: List[str]) -> float:
        tot = sum(cat_totals.get(n, 0) for n in names)
        pas = sum(counts.get(n, 0) for n in names)
        return round(pas / tot, 4) if tot else 0.0

    report: Dict[str, Any] = {
        "dataset_version": raw["dataset_version"],
        "embedding_backend": embedding_backend,
        "llm_mode": llm_mode,
        "dataset_size": total,
        "memory_mesh": {
            "passed_count": mm_passed_cnt,
            "failed_count": total - mm_passed_cnt,
            "metrics": {
                "overall_pass_rate": round(mm_passed_cnt / total, 4) if total else 0.0,
                "answer_correctness": round(mm_answer_passes / total, 4) if total else 0.0,
                "lifecycle_status_accuracy": round(mm_status_passes / total, 4) if total else 0.0,
                "current_state_accuracy": _cat_acc(mm_cat_passes, ["knowledge_updates", "out_of_order_ingestion", "duplicate_paraphrases"]),
                "historical_state_accuracy": _cat_acc(mm_cat_passes, ["historical_retrieval", "temporal_overlap_boundaries"]),
                "conflict_handling_accuracy": _cat_acc(mm_cat_passes, ["contradictions", "source_reliability", "memory_poisoning", "dependency_impact"]),
                "context_separation_accuracy": _cat_acc(mm_cat_passes, ["context_separation"]),
                "unsupported_answer_rate": _cat_acc(mm_cat_passes, ["unsupported_questions"]),
                "longmemeval_subset_accuracy": _cat_acc(mm_cat_passes, ["longmemeval_subset"]),
                "stale_answer_error_rate": round(mm_stale_errors / total, 4) if total else 0.0,
                "evidence_accuracy": round(prov_passed / prov_checked, 4) if prov_checked else 0.0,
                "retrieval_precision": round(sum(mm_precisions) / total, 4) if total else 0.0,
                "retrieval_recall": round(sum(mm_recalls) / total, 4) if total else 0.0,
                "avg_latency_ms": round(sum(mm_latencies) / total, 3) if total else 0.0,
                "p95_latency_ms": _percentile(mm_latencies, 0.95),
            },
        },
        "baseline_vector_rag": {
            "passed_count": rag_passed_cnt,
            "failed_count": total - rag_passed_cnt,
            "metrics": {
                "overall_pass_rate": round(rag_passed_cnt / total, 4) if total else 0.0,
                "current_state_accuracy": _cat_acc(rag_cat_passes, ["knowledge_updates", "out_of_order_ingestion", "duplicate_paraphrases"]),
                "historical_state_accuracy": _cat_acc(rag_cat_passes, ["historical_retrieval", "temporal_overlap_boundaries"]),
                "conflict_handling_accuracy": _cat_acc(rag_cat_passes, ["contradictions", "source_reliability", "memory_poisoning", "dependency_impact"]),
                "context_separation_accuracy": _cat_acc(rag_cat_passes, ["context_separation"]),
                "unsupported_answer_rate": _cat_acc(rag_cat_passes, ["unsupported_questions"]),
                "longmemeval_subset_accuracy": _cat_acc(rag_cat_passes, ["longmemeval_subset"]),
                "stale_answer_error_rate": round(rag_stale_errors / total, 4) if total else 0.0,
                "avg_latency_ms": round(sum(rag_latencies) / total, 3) if total else 0.0,
                "p95_latency_ms": _percentile(rag_latencies, 0.95),
            },
        },
        "category_breakdown": {
            cat: {
                "total": tot,
                "memory_mesh_passed": mm_cat_passes.get(cat, 0),
                "baseline_rag_passed": rag_cat_passes.get(cat, 0),
            }
            for cat, tot in cat_totals.items()
        },
        "failures": [r for r in mm_results if not r["passed"]],
        "results": mm_results,
        "limitations": [
            f"Run executed with llm_mode={llm_mode} and embedding_backend={embedding_backend}.",
            "LongMemEval-compatible subset (6 cases) is a custom synthetic adaptation covering LongMemEval axes, not the full official LongMemEval dataset.",
            "Live Gemini generation benchmark is reported separately when GEMINI_API_KEY is supplied.",
        ],
    }

    if save_report:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        out_path = RESULTS_DIR / "advanced_eval_latest.json"
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run MemoryMesh Advanced Held-Out Evaluation Lab")
    parser.add_argument("--backend", default="sentence_transformers", choices=["sentence_transformers", "hash"])
    parser.add_argument("--llm", default="fallback", choices=["fallback", "gemini"])
    parser.add_argument("--save", action="store_true", help="Save report to evaluation/results/advanced_eval_latest.json")
    args = parser.parse_args()

    report = run_advanced_evaluation(
        embedding_backend=args.backend,
        llm_mode=args.llm,
        save_report=args.save,
    )
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, indent=2))


if __name__ == "__main__":
    main()


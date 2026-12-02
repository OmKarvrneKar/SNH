"""Repeatable retrieval and grounded-QA evaluation runner for MemoryMesh (Milestone 3)."""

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

from app.core.config import Settings
from app.core.enums import SourceType
from app.database.init_db import init_db
from app.database.session import build_engine
from app.schemas.memory import IngestRequest
from app.schemas.query import QueryRequest
from app.services.conflict_engine.ingestion import IngestionService
from app.services.extraction.extractor import FactExtractor
from app.services.extraction.fallback_provider import FallbackExtractor
from app.services.retrieval.embedder import Embedder
from app.services.retrieval.qa_synthesizer import GroundedQAService
from app.services.retrieval.query_understanding import QueryUnderstandingService
from app.services.retrieval.retriever import HybridRetriever


DEFAULT_DATASET_PATH = Path(__file__).resolve().parent / "test_cases.json"
RESULTS_DIR = Path(__file__).resolve().parent / "results"


def _percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil(pct * len(ordered)) - 1))
    return round(ordered[idx], 3)


def run_retrieval_evaluation(
    dataset_path: Path = DEFAULT_DATASET_PATH,
    embedding_backend: str = "sentence_transformers",
    save_report: bool = False,
) -> Dict[str, Any]:
    """Execute the controlled retrieval/QA dataset on an isolated temp DB and compute real metrics."""
    raw = json.loads(dataset_path.read_text(encoding="utf-8"))
    ref_date = datetime.fromisoformat(raw["reference_date"].replace("Z", "+00:00"))
    cases = raw["cases"]

    with tempfile.TemporaryDirectory() as tmp_dir:
        db_file = Path(tmp_dir) / "eval_retrieval.db"
        engine = build_engine(f"sqlite:///{db_file}")
        init_db(engine)
        Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

        settings = Settings(llm_provider="fallback", embedding_backend=embedding_backend)
        embedder = Embedder(model_name=settings.embedding_model, backend=embedding_backend)
        ingest_svc = IngestionService(
            extractor=FactExtractor(primary_provider=FallbackExtractor()),
            embedder=embedder,
            settings=settings,
            clock=lambda: ref_date,
        )
        qa_svc = GroundedQAService(
            parser=QueryUnderstandingService(),
            retriever=HybridRetriever(embedder=embedder, settings=settings),
            settings=settings,
        )

        with Session() as db:
            for ev in raw["setup_events"]:
                ingest_svc.ingest(
                    db,
                    IngestRequest(
                        text=ev["text"],
                        source_type=SourceType(ev["source_type"]),
                        source_name=ev["source_name"],
                        reported_at=ref_date,
                        reference_date=ref_date,
                    ),
                )

            case_results: List[Dict[str, Any]] = []
            latencies_ms: List[float] = []
            precision_scores: List[float] = []
            recall_scores: List[float] = []

            cat_totals: Dict[str, int] = {}
            cat_passes: Dict[str, int] = {}
            prov_checked = 0
            prov_passed = 0

            for case in cases:
                as_of_dt: Optional[datetime] = None
                if case.get("as_of"):
                    as_of_dt = datetime.fromisoformat(case["as_of"].replace("Z", "+00:00"))

                t0 = time.perf_counter()
                resp = qa_svc.answer_question(
                    db,
                    QueryRequest(
                        question=case["question"],
                        as_of=as_of_dt,
                        reference_date=ref_date,
                    ),
                )
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
                latencies_ms.append(elapsed_ms)

                answer_lower = resp.answer.lower()
                status_ok = resp.status.value == case["expected_status"]
                contains_ok = all(tok.lower() in answer_lower for tok in case["expected_answer_contains"])
                excludes_ok = all(tok.lower() not in answer_lower for tok in case["expected_answer_excludes"])

                expected_vals = set(case["expected_evidence_values"])
                retrieved_vals = {e.value for e in resp.evidence}
                if expected_vals:
                    tp = len(expected_vals & retrieved_vals)
                    prec = tp / len(retrieved_vals) if retrieved_vals else 0.0
                    rec = tp / len(expected_vals)
                else:
                    prec = 1.0 if not retrieved_vals else 0.0
                    rec = 1.0
                precision_scores.append(prec)
                recall_scores.append(rec)

                prov_ok = True
                if case["require_sources"]:
                    prov_checked += 1
                    has_mem_ref = any(e.memory_id in resp.answer for e in resp.evidence)
                    has_src = len(resp.sources) > 0
                    prov_ok = has_mem_ref and has_src
                    if prov_ok:
                        prov_passed += 1

                passed = status_ok and contains_ok and excludes_ok and (rec == 1.0) and prov_ok
                cat = case["category"]
                cat_totals[cat] = cat_totals.get(cat, 0) + 1
                cat_passes[cat] = cat_passes.get(cat, 0) + (1 if passed else 0)

                case_results.append(
                    {
                        "id": case["id"],
                        "category": cat,
                        "question": case["question"],
                        "passed": passed,
                        "expected_status": case["expected_status"],
                        "actual_status": resp.status.value,
                        "expected_evidence": sorted(expected_vals),
                        "retrieved_evidence": sorted(retrieved_vals),
                        "precision": round(prec, 4),
                        "recall": round(rec, 4),
                        "provenance_ok": prov_ok,
                        "latency_ms": elapsed_ms,
                        "actual_answer": resp.answer,
                    }
                )

        engine.dispose()

    def _cat_acc(name: str) -> float:
        total = cat_totals.get(name, 0)
        return round(cat_passes.get(name, 0) / total, 4) if total else 0.0

    total_cases = len(case_results)
    total_passed = sum(1 for c in case_results if c["passed"])
    failures = [c for c in case_results if not c["passed"]]

    report: Dict[str, Any] = {
        "dataset_version": raw["dataset_version"],
        "embedding_backend": embedding_backend,
        "dataset_size": total_cases,
        "passed_count": total_passed,
        "failed_count": len(failures),
        "metrics": {
            "overall_pass_rate": round(total_passed / total_cases, 4) if total_cases else 0.0,
            "retrieval_precision": round(sum(precision_scores) / total_cases, 4) if total_cases else 0.0,
            "retrieval_recall": round(sum(recall_scores) / total_cases, 4) if total_cases else 0.0,
            "current_state_accuracy": _cat_acc("current_state"),
            "historical_accuracy": _cat_acc("historical_state"),
            "context_separation_accuracy": _cat_acc("context_separation"),
            "conflict_disclosure_accuracy": _cat_acc("conflict_disclosure"),
            "provenance_accuracy": round(prov_passed / prov_checked, 4) if prov_checked else 0.0,
            "unsupported_rejection_rate": _cat_acc("unsupported_rejection"),
            "avg_latency_ms": round(sum(latencies_ms) / total_cases, 3) if total_cases else 0.0,
            "p95_latency_ms": _percentile(latencies_ms, 0.95),
        },
        "category_breakdown": {
            cat: {"passed": cat_passes.get(cat, 0), "total": total}
            for cat, total in cat_totals.items()
        },
        "failures": failures,
        "results": case_results,
        "limitations": [
            "Evaluation executed using deterministic FallbackExtractor and template GroundedQAService (no external Gemini API calls).",
            "Dataset covers controlled software-architecture scenarios (22 cases); broader open-domain prose requires GeminiProvider.",
        ],
    }

    if save_report:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        out_path = RESULTS_DIR / "milestone3_eval_latest.json"
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run MemoryMesh Milestone 3 Retrieval & QA Evaluation")
    parser.add_argument("--backend", default="sentence_transformers", choices=["sentence_transformers", "hash"])
    parser.add_argument("--save", action="store_true", help="Write report JSON to evaluation/results/")
    args = parser.parse_args()

    report = run_retrieval_evaluation(embedding_backend=args.backend, save_report=args.save)
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, indent=2))


if __name__ == "__main__":
    main()


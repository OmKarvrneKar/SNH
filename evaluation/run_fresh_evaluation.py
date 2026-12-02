"""Runner for the frozen 28-case untouched evaluation (fallback & live Gemini fair comparison)."""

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

from app.core.config import get_settings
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


FRESH_DATASET_PATH = Path(__file__).resolve().parent / "fresh_untouched_eval.json"
RESULTS_DIR = Path(__file__).resolve().parent / "results"

ABSTENTION_TOKENS = (
    "no stored",
    "insufficient",
    "does not contain",
    "not contain",
    "no information",
    "not recorded",
    "cannot verify",
    "unknown",
    "uncertain",
    "not specify",
    "no matching",
)


def _percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil(pct * len(ordered)) - 1))
    return round(ordered[idx], 3)


def _check_factual_answer(answer: str, case: Dict[str, Any]) -> Dict[str, Any]:
    lower = answer.lower()
    fact_tokens = case.get("expected_fact_contains", [])
    matched = [t for t in fact_tokens if t.lower() in lower]
    missing = [t for t in fact_tokens if t.lower() not in lower]
    leaked = [t for t in case.get("expected_answer_excludes", []) if t.lower() in lower]

    abstention_ok = True
    if case.get("expected_status") == "NOT_FOUND":
        abstention_ok = any(tok in lower for tok in ABSTENTION_TOKENS)

    passed = (len(missing) == 0) and (len(leaked) == 0) and abstention_ok
    return {
        "answer_correct": passed,
        "matched": matched,
        "missing": missing,
        "stale_leaked": leaked,
        "abstention_ok": abstention_ok,
    }


def run_fresh_evaluation(
    dataset_path: Path = FRESH_DATASET_PATH,
    embedding_backend: str = "sentence_transformers",
    llm_mode: str = "fallback",
    gemini_subset_only: bool = False,
    max_scenarios: Optional[int] = None,
    pace_seconds: float = 0.0,
    save_report: bool = False,
) -> Dict[str, Any]:
    raw = json.loads(dataset_path.read_text(encoding="utf-8"))
    ref_date = datetime.fromisoformat(raw["reference_date"].replace("Z", "+00:00"))
    cfg = get_settings()

    if llm_mode == "gemini" and not cfg.gemini_api_key.strip():
        return {
            "dataset_version": raw["dataset_version"],
            "llm_mode": "gemini",
            "status": "skipped_no_credentials",
            "reason": "GEMINI_API_KEY is missing.",
        }

    settings = cfg.model_copy(update={"llm_provider": llm_mode, "embedding_backend": embedding_backend})
    embedder = Embedder(model_name=settings.embedding_model, backend=embedding_backend)

    scenarios = raw["scenarios"]
    if gemini_subset_only:
        scenarios = [s for s in scenarios if s.get("gemini_subset")]
    if max_scenarios is not None and max_scenarios > 0:
        scenarios = scenarios[:max_scenarios]

    results: List[Dict[str, Any]] = []
    mm_latencies: List[float] = []
    rag_latencies: List[float] = []
    mm_answer_ok_cnt = 0
    rag_answer_ok_cnt = 0
    mm_stale_cnt = 0
    rag_stale_cnt = 0
    mm_lifecycle_ok_cnt = 0
    prov_checked = 0
    prov_ok_cnt = 0
    cat_stats: Dict[str, Dict[str, int]] = {}

    for sc in scenarios:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_file = Path(tmp_dir) / f"{sc['scenario_id']}.db"
            engine = build_engine(f"sqlite:///{db_file}")
            init_db(engine)
            Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

            extractor = (
                FactExtractor.from_settings(settings)
                if llm_mode == "gemini"
                else FactExtractor(primary_provider=FallbackExtractor())
            )
            ingest_svc = IngestionService(extractor=extractor, embedder=embedder, settings=settings, clock=lambda: ref_date)
            qa_svc = GroundedQAService(
                parser=QueryUnderstandingService(),
                retriever=HybridRetriever(embedder=embedder, settings=settings),
                settings=settings,
            )
            rag = VectorRAGBaseline(embedder=embedder, settings=settings)

            with Session() as db:
                try:
                    for ev in sc["events"]:
                        if pace_seconds > 0:
                            time.sleep(pace_seconds)
                        st = SourceType(ev["source_type"])
                        ingest_svc.ingest(
                            db,
                            IngestRequest(
                                text=ev["text"],
                                source_type=st,
                                source_name=ev["source_name"],
                                reported_at=ref_date,
                                reference_date=ref_date,
                            ),
                        )
                        rag.ingest_statement(
                            text=ev["text"],
                            source_type=st,
                            source_name=ev["source_name"],
                            reported_at=ref_date,
                        )

                    for case in sc["cases"]:
                        as_of_dt: Optional[datetime] = None
                        if case.get("as_of"):
                            as_of_dt = datetime.fromisoformat(case["as_of"].replace("Z", "+00:00"))

                        if pace_seconds > 0:
                            time.sleep(pace_seconds)
                        t0 = time.perf_counter()
                        mm_resp = qa_svc.answer_question(
                            db,
                            QueryRequest(question=case["question"], as_of=as_of_dt, reference_date=ref_date),
                        )
                        mm_ms = round((time.perf_counter() - t0) * 1000.0, 3)
                        mm_latencies.append(mm_ms)

                        mm_chk = _check_factual_answer(mm_resp.answer, case)
                        if mm_chk["answer_correct"]:
                            mm_answer_ok_cnt += 1
                        if mm_chk["stale_leaked"]:
                            mm_stale_cnt += 1

                        status_ok = mm_resp.status.value == case["expected_status"]
                        if status_ok:
                            mm_lifecycle_ok_cnt += 1

                        prov_ok = True
                        if case["require_sources"]:
                            prov_checked += 1
                            prov_ok = any(e.memory_id in mm_resp.answer for e in mm_resp.evidence) and len(mm_resp.sources) > 0
                            if prov_ok:
                                prov_ok_cnt += 1

                        if pace_seconds > 0:
                            time.sleep(pace_seconds)
                        t1 = time.perf_counter()
                        rag_ans, rag_mode, _ = rag.answer_question(question=case["question"], top_k=4)
                        rag_ms = round((time.perf_counter() - t1) * 1000.0, 3)
                        rag_latencies.append(rag_ms)

                        rag_chk = _check_factual_answer(rag_ans, case)
                        if rag_chk["answer_correct"]:
                            rag_answer_ok_cnt += 1
                        if rag_chk["stale_leaked"]:
                            rag_stale_cnt += 1

                        cat = case["category"]
                        st_rec = cat_stats.setdefault(cat, {"total": 0, "mm_answer_ok": 0, "rag_answer_ok": 0, "mm_lifecycle_ok": 0})
                        st_rec["total"] += 1
                        if mm_chk["answer_correct"]:
                            st_rec["mm_answer_ok"] += 1
                        if rag_chk["answer_correct"]:
                            st_rec["rag_answer_ok"] += 1
                        if status_ok:
                            st_rec["mm_lifecycle_ok"] += 1

                        results.append(
                            {
                                "id": case["id"],
                                "category": cat,
                                "question": case["question"],
                                "mm_answer_correct": mm_chk["answer_correct"],
                                "rag_answer_correct": rag_chk["answer_correct"],
                                "mm_status_matched": status_ok,
                                "expected_status": case["expected_status"],
                                "actual_status": mm_resp.status.value,
                                "provenance_ok": prov_ok,
                                "mm_stale_leaked": mm_chk["stale_leaked"],
                                "rag_stale_leaked": rag_chk["stale_leaked"],
                                "mm_missing": mm_chk["missing"],
                                "rag_missing": rag_chk["missing"],
                                "mm_latency_ms": mm_ms,
                                "rag_latency_ms": rag_ms,
                                "rag_mode": rag_mode,
                                "mm_answer": mm_resp.answer,
                                "rag_answer": rag_ans,
                            }
                        )
                finally:
                    db.close()
                    engine.dispose()

    n = len(results)
    case_by_id: Dict[str, Dict[str, Any]] = {}
    for sc in scenarios:
        for c in sc["cases"]:
            case_by_id[c["id"]] = c

    def _rate(cat_names: List[str], key: str) -> float:
        tot = sum(cat_stats.get(c, {}).get("total", 0) for c in cat_names)
        ok = sum(cat_stats.get(c, {}).get(key, 0) for c in cat_names)
        return round(ok / tot, 4) if tot else 0.0

    # Explicit denominator checks so historical_accuracy includes before-date/as_of history even in out_of_order scenarios
    temporal_history_ids = {
        c["id"]
        for c in case_by_id.values()
        if (
            c["category"] in {"historical_questions", "temporal_updates"}
            or bool(c.get("as_of"))
            or "before " in c["question"].lower()
        )
        and c["expected_status"] != "UNCERTAIN"  # Exclude future-date abstention cases
    }
    stale_applicable_ids = {
        c["id"] for c in case_by_id.values() if bool(c.get("expected_answer_excludes"))
    }
    unsupported_ids = {
        c["id"] for c in case_by_id.values() if c["category"] == "unsupported_questions"
    }

    mm_temp_hist_ok = sum(1 for r in results if r["id"] in temporal_history_ids and r["mm_answer_correct"])
    rag_temp_hist_ok = sum(1 for r in results if r["id"] in temporal_history_ids and r["rag_answer_correct"])
    mm_stale_applicable = sum(1 for r in results if r["id"] in stale_applicable_ids and r["mm_stale_leaked"])
    rag_stale_applicable = sum(1 for r in results if r["id"] in stale_applicable_ids and r["rag_stale_leaked"])
    temp_hist_n = len(temporal_history_ids)
    stale_n = len(stale_applicable_ids)
    unsup_n = len(unsupported_ids)

    report: Dict[str, Any] = {
        "evaluation_kind": "post_fix_regression",
        "dataset_version": raw["dataset_version"],
        "embedding_backend": embedding_backend,
        "embedding_model": settings.embedding_model,
        "llm_mode": llm_mode,
        "gemini_model": settings.gemini_model if llm_mode == "gemini" else None,
        "gemini_subset_only": gemini_subset_only,
        "dataset_size": n,
        "denominators": {
            "total_cases": n,
            "all_temporal_history_cases": temp_hist_n,
            "category_historical_and_temporal_cases": sum(
                cat_stats.get(c, {}).get("total", 0) for c in ("historical_questions", "temporal_updates")
            ),
            "stale_applicable_cases": stale_n,
            "unsupported_cases": unsup_n,
            "evidence_checked_cases": prov_checked,
        },
        "memory_mesh": {
            "answer_correct_count": mm_answer_ok_cnt,
            "answer_correctness": round(mm_answer_ok_cnt / n, 4) if n else 0.0,
            "lifecycle_status_accuracy": round(mm_lifecycle_ok_cnt / n, 4) if n else 0.0,
            "stale_answer_error_rate": round(mm_stale_cnt / n, 4) if n else 0.0,
            "stale_answer_error_rate_applicable": round(mm_stale_applicable / stale_n, 4) if stale_n else 0.0,
            "all_temporal_history_accuracy": round(mm_temp_hist_ok / temp_hist_n, 4) if temp_hist_n else 0.0,
            "historical_accuracy": _rate(["historical_questions", "temporal_updates"], "mm_answer_ok"),
            "conflict_disclosure": _rate(["conflicting_authoritative_sources", "false_source_authority", "dependency_impact"], "mm_answer_ok"),
            "evidence_accuracy": round(prov_ok_cnt / prov_checked, 4) if prov_checked else 0.0,
            "unsupported_rejection": _rate(["unsupported_questions"], "mm_answer_ok"),
            "avg_latency_ms": round(sum(mm_latencies) / n, 3) if n else 0.0,
            "p95_latency_ms": _percentile(mm_latencies, 0.95),
        },
        "baseline_vector_rag": {
            "answer_correct_count": rag_answer_ok_cnt,
            "answer_correctness": round(rag_answer_ok_cnt / n, 4) if n else 0.0,
            "stale_answer_error_rate": round(rag_stale_cnt / n, 4) if n else 0.0,
            "stale_answer_error_rate_applicable": round(rag_stale_applicable / stale_n, 4) if stale_n else 0.0,
            "all_temporal_history_accuracy": round(rag_temp_hist_ok / temp_hist_n, 4) if temp_hist_n else 0.0,
            "historical_accuracy": _rate(["historical_questions", "temporal_updates"], "rag_answer_ok"),
            "conflict_disclosure": _rate(["conflicting_authoritative_sources", "false_source_authority", "dependency_impact"], "rag_answer_ok"),
            "unsupported_rejection": _rate(["unsupported_questions"], "rag_answer_ok"),
            "avg_latency_ms": round(sum(rag_latencies) / n, 3) if n else 0.0,
            "p95_latency_ms": _percentile(rag_latencies, 0.95),
        },
        "category_breakdown": cat_stats,
        "mm_failures": [r for r in results if not r["mm_answer_correct"] or not r["mm_status_matched"]],
        "results": results,
        "limitations": [
            f"Post-fix regression run on the frozen 28-case dataset (llm_mode={llm_mode}, embedding_backend={embedding_backend}); original untouched artifacts preserved separately.",
            "Answer correctness evaluates factual accuracy and abstention without requiring MemoryMesh-specific status strings from Baseline RAG.",
            "Both category-scoped historical_accuracy and cross-category all_temporal_history_accuracy (including f_ooo_2) are reported alongside stale_applicable_cases denominators.",
        ],
    }

    if save_report:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        fname = "post_fix_fresh_regression_gemini.json" if llm_mode == "gemini" else "post_fix_fresh_regression_fallback.json"
        (RESULTS_DIR / fname).write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run untouched 28-case evaluation")
    parser.add_argument("--backend", default="sentence_transformers", choices=["sentence_transformers", "hash"])
    parser.add_argument("--llm", default="fallback", choices=["fallback", "gemini"])
    parser.add_argument("--gemini-subset", action="store_true")
    parser.add_argument("--max-scenarios", type=int, default=None)
    parser.add_argument("--pace-seconds", type=float, default=0.0)
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()

    rep = run_fresh_evaluation(
        embedding_backend=args.backend,
        llm_mode=args.llm,
        gemini_subset_only=args.gemini_subset,
        max_scenarios=args.max_scenarios,
        pace_seconds=args.pace_seconds,
        save_report=args.save,
    )
    print(json.dumps({k: v for k, v in rep.items() if k != "results"}, indent=2))


if __name__ == "__main__":
    main()


"""Automated verification of the Milestone 3 repeatable retrieval and QA evaluation suite."""

import sys
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent.parent.parent / "evaluation"
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

from run_evaluation import run_retrieval_evaluation
from run_advanced_evaluation import run_advanced_evaluation


def test_retrieval_qa_evaluation_suite():
    """Run all 22 controlled retrieval & QA benchmark cases using real all-MiniLM-L6-v2 embeddings."""
    report = run_retrieval_evaluation(embedding_backend="sentence_transformers", save_report=False)
    assert report["dataset_size"] == 22
    assert report["failed_count"] == 0, f"Failures: {report['failures']}"

    metrics = report["metrics"]
    assert metrics["overall_pass_rate"] == 1.0
    assert metrics["retrieval_recall"] == 1.0
    assert metrics["current_state_accuracy"] == 1.0
    assert metrics["historical_accuracy"] == 1.0
    assert metrics["context_separation_accuracy"] == 1.0
    assert metrics["conflict_disclosure_accuracy"] == 1.0
    assert metrics["provenance_accuracy"] == 1.0
    assert metrics["unsupported_rejection_rate"] == 1.0
    assert metrics["avg_latency_ms"] >= 0.0


from app.core.config import get_settings


def test_advanced_heldout_evaluation_suite_and_gemini_skip():
    """Verify the 72-case held-out benchmark runs cleanly and skips Gemini honestly without credentials."""
    report = run_advanced_evaluation(
        embedding_backend="hash",
        llm_mode="fallback",
        save_report=False,
    )
    assert report["dataset_size"] == 72
    assert report["memory_mesh"]["passed_count"] == 72
    assert report["memory_mesh"]["metrics"]["stale_answer_error_rate"] == 0.0
    assert report["baseline_vector_rag"]["passed_count"] < report["memory_mesh"]["passed_count"]

    if not get_settings().gemini_api_key.strip():
        gemini_skipped = run_advanced_evaluation(embedding_backend="hash", llm_mode="gemini", save_report=False)
        assert gemini_skipped["status"] == "skipped_no_credentials"


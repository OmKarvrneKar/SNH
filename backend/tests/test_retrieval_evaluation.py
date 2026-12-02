"""Automated verification of the Milestone 3 repeatable retrieval and QA evaluation suite."""

import sys
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent.parent.parent / "evaluation"
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

from run_evaluation import run_retrieval_evaluation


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


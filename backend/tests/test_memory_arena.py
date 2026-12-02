"""Tests for Memory Arena fair Vector RAG vs MemoryMesh comparison API and runner."""

from fastapi.testclient import TestClient

from app.main import create_app


def test_arena_presets_and_fair_comparison_outcomes():
    """Verify GET /arena/presets and POST /arena/compare execute both systems fairly and isolate DB state."""
    app = create_app(run_init_db=False)
    with TestClient(app) as client:
        presets_res = client.get("/api/v1/arena/presets")
        assert presets_res.status_code == 200
        presets = presets_res.json()
        assert len(presets) >= 5

        for preset in presets:
            res = client.post(
                "/api/v1/arena/compare",
                json={
                    "statements": preset["statements"],
                    "question": preset["question"],
                    "as_of": preset["as_of"],
                    "context": preset["context"],
                    "reference_date": preset["reference_date"],
                    "embedding_backend": "hash",
                    "top_k": 4,
                    "ground_truth": preset["ground_truth"],
                },
            )
            assert res.status_code == 200
            body = res.json()
            assert body["statements_count"] == len(preset["statements"])
            assert body["baseline_rag"]["total_latency_ms"] >= 0.0
            assert body["memory_mesh"]["total_latency_ms"] >= 0.0
            assert len(body["baseline_rag"]["retrieved_chunks"]) > 0
            assert body["memory_mesh"]["correctness"]["evaluated"] is True
            assert body["memory_mesh"]["correctness"]["passed"] is True
            assert body["baseline_rag"]["correctness"]["evaluated"] is True


def test_arena_allows_baseline_rag_to_succeed_on_simple_unconflicted_fact():
    """Fairness check: on clean unconflicted facts, both Baseline RAG and MemoryMesh succeed."""
    app = create_app(run_init_db=False)
    with TestClient(app) as client:
        res = client.post(
            "/api/v1/arena/compare",
            json={
                "statements": [
                    {
                        "text": "Project Horizon uses PostgreSQL.",
                        "source_type": "official_doc",
                        "source_name": "horizon_doc",
                    }
                ],
                "question": "What database does Project Horizon use?",
                "embedding_backend": "hash",
                "ground_truth": {
                    "expected_answer_contains": ["PostgreSQL"],
                    "expected_answer_excludes": [],
                    "expected_status": "SUPPORTED",
                },
            },
        )
        assert res.status_code == 200
        data = res.json()
        assert data["baseline_rag"]["correctness"]["passed"] is True
        assert data["memory_mesh"]["correctness"]["passed"] is True


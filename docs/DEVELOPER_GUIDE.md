# MemoryMesh Developer Guide

Concise reference for engineers maintaining, extending, or deploying MemoryMesh.

---

## 1. Repository Layout

- `backend/app/core/`: Runtime configuration (`config.py`), domain enums (`enums.py`), and public-deployment security guards (`security.py`).
- `backend/app/models/memory.py`: 7 SQLAlchemy 2.0 ORM tables (`entities`, `sources`, `memories`, `memory_provenances`, `memory_relationships`, `conflict_records`, `evaluation_runs`).
- `backend/app/services/extraction/`:
  - `gemini_provider.py`: `GeminiExtractor` (`google-genai` structured schema using `Literal[...]` enum compatibility + `<untrusted_source_text>` isolation).
  - `fallback_provider.py`: Deterministic regex/spacy-free `FallbackExtractor`.
  - `extractor.py`: `FactExtractor` orchestrator applying `_ground_evidence`, `has_temporal_expression` date guard, `detect_hedging`, `detect_adversarial_signals`, and self-referential context cleanup.
- `backend/app/services/temporal/`: Bi-temporal parsing (`resolver.py`) and half-open `[valid_from, valid_to)` overlap checks (`validity.py`).
- `backend/app/services/conflict_engine/`:
  - `matcher.py`: Exact + `all-MiniLM-L6-v2` candidate lookup.
  - `classifier.py`: Pure, stateless 7-way classifier (`INSERT`, `DUPLICATE_MERGE`, `SUPERSEDE`, `COEXIST`, `CONTRADICT`, `REJECT`, `REVIEW`).
  - `state_transition.py`: Atomic SQLAlchemy mutations + decision explanation assembly (`DecisionExplanationOut`).
  - `dependency_tracker.py`: Automatic `DEPENDS_ON` edge creation + bounded cycle-safe BFS (`max_hops`) flagging affected memories `NEEDS_REVIEW`.
  - `manual_resolution.py`: `CONFIRM_EXISTING`, `ACCEPT_INCOMING`, `MARK_COEXIST`, `REJECT_INCOMING`, `CONFIRM_DOWNSTREAM`.
- `backend/app/services/retrieval/`: `query_understanding.py`, 9-signal `retriever.py`, and `qa_synthesizer.py` (live Gemini or grounded template fallback + abstention detection).
- `backend/app/services/arena/`: Fair `VectorRAGBaseline` (`baseline_rag.py`) and `MemoryArenaService` (`runner.py`).
- `frontend/src/pages/`: 10 React routes wired to `/api/v1` via `frontend/src/services/api.ts`.
- `evaluation/`: `run_evaluation.py` (22-case dev), `run_advanced_evaluation.py` (72-case regression), and `run_fresh_evaluation.py` (28-case frozen untouched benchmark).

---

## 2. Core Data Flow (Ingest -> Classify -> Propagate)

1. `POST /api/v1/memories/ingest` passes `IngestRequest` through `enforce_llm_rate_limit`.
2. `IngestionService.ingest` stores an immutable `Source` record (computing reliability from `SOURCE_RELIABILITY_MAP`).
3. `FactExtractor` runs Gemini (when `resolved_llm_provider == "gemini"`) or Fallback, then validates verbatim evidence, strips ungrounded dates, amplifies hedging, and penalizes prompt injection/authority spoofing.
4. Claims normalize to canonical keys (`normalize_entity`, `canonicalize_attribute`, `canonicalize_context`) and resolve `[valid_from, valid_to)` using explicit `reference_date`.
5. `CandidateMatcher` fetches existing active/historical memories on the same `(entity, attribute)` plus semantic similarity candidates.
6. `classify_conflict` returns a pure `ConflictClassification` (`rule_trace`, reasoning summary, state mutations).
7. `apply_classification_decision` applies updates atomically inside `db.commit()` (rolling back cleanly on error) and invokes `DependencyTracker` to link `DEPENDS_ON` edges and mark downstream active memories `NEEDS_REVIEW` when a dependency is superseded.

---

## 3. Adding Capabilities Safely

- **New Extraction Provider:** Implement `ExtractionProvider.extract(...)` in `backend/app/services/extraction/base.py` and register it in `FactExtractor`. Preserve `ExtractionError` raising so automatic fallback remains intact.
- **New Conflict Rule:** Modify `classify_conflict` in `backend/app/services/conflict_engine/classifier.py` and append a descriptive identifier to `rule_trace`. Never perform DB writes inside `classifier.py`.
- **New Dependency Edge Pattern:** Extend `DependencyTracker.infer_dependencies` (`dependency_tracker.py`). Always guard traversals with `visited` and `max_hops`.
- **Do Not Tune on `evaluation/fresh_untouched_eval.json`:** Treat `fresh_untouched_eval.json` as an immutable freeze; add new regression cases to `evaluation/heldout_benchmark.json` instead.

---

## 4. Environment, Testing & Security Controls

- **Local Development (`backend/.env`):** Keep `LLM_PROVIDER=auto` (falls back deterministically when `GEMINI_API_KEY` is blank). Never commit `backend/.env`.
- **Unit Tests (`backend/tests/conftest.py`):** Forces `LLM_PROVIDER=fallback` automatically across `pytest -v` so offline tests never burn live Gemini quota.
  - Run backend tests: `cd backend && python -m pytest -v`
  - Run frontend checks: `cd frontend && npm test && npm run build`
- **Compose deployment controls:**
  - `PUBLIC_DEMO_MODE=true` and `ALLOW_DESTRUCTIVE_DEMO_ROUTES=false` are the persistent stack defaults. Shared mutations require a configured admin key and a valid `X-Admin-Key` header.
  - `LLM_RATE_LIMIT_PER_MINUTE=20` caps per-client burst calls to AI endpoints (`/memories/ingest`, `/query`, `/arena/compare`, `/evaluations/advanced/run`).
  - Specify exact `CORS_ORIGINS` for the deployed frontend. SQLite is the verified default. Test optional PostgreSQL compatibility in the target environment before deployment.


# MemoryMesh — Final Repository Audit (SNH-AI-03)

**Audit Date:** December 2, 2026  
**Target:** SpectoV National Hackathon — Problem Statement **SNH-AI-03** (*Conflict-Aware Long-Term AI Memory*)  
**Audit Scope:** Read-only code & configuration review, automated test/build/evaluation execution, and non-destructive live integration checks. No application code was modified.

---

## Executive Verdict

MemoryMesh has a cohesive, working end-to-end architecture across FastAPI, SQLAlchemy 2.0, hybrid retrieval/QA, dependency propagation, and a React/TypeScript console. All **37/37 backend tests**, **22/22 controlled evaluation cases** (with real `all-MiniLM-L6-v2` embeddings), the **frontend TypeScript + Vite production build**, and **live FastAPI + Vite integration** passed.

However, **four P1 submission-readiness gaps** require attention before judging/submission:
1. **Gemini is inactive in the current environment:** `backend/.env` has `LLM_PROVIDER=auto` with an empty `GEMINI_API_KEY` (and OS `GEMINI_API_KEY` is unset), so the live backend falls back to `FallbackExtractor` and template QA (`llm_provider: "fallback"`). Live Gemini API behavior is **unverified**.
2. **Stale `backend/memorymesh.db` on disk:** The local SQLite file currently holds older pre-dependency-tracker Project Atlas rows (`Render` has `status=CURRENT`, `0` `DEPENDS_ON` edges, `open_conflicts=1`) rather than the current pipeline output (`Render` as `NEEDS_REVIEW`, `3` `DEPENDS_ON` edges, `open_conflicts=2`).
3. **Outdated `README.md` "Incomplete / Deferred" section:** `README.md` still claims `DEPENDS_ON` propagation and `docker-compose.yml` are incomplete/deferred, even though both are already present in the repository (`backend/app/services/conflict_engine/dependency_tracker.py` and `docker-compose.yml`).
4. **Hardcoded `2026-12-01` demo `reference_date` in UI & unverified Docker stack:** `frontend/src/pages/AskMemoryMeshPage.tsx` hardcodes `reference_date: "2026-12-01T12:00:00Z"`, which treats real dates from `2026-12-02` onward as unverified future dates; additionally, `docker-compose.yml` was not executed/verified end-to-end, and `frontend`'s `npm test` script fails because `vitest` is not installed.

---

## 1. Current Architecture

### High-Level System Overview

```text
React 18 + TypeScript + Vite Console (frontend/)
  ├── Pages: Dashboard, Ask MemoryMesh, Memory Explorer, Ingest, Timeline, Conflicts, Memory Graph, Evaluation
  ├── Viz: @xyflow/react (MemoryFlowGraph), Recharts (EvaluationPage), MemoryDetailDrawer
  └── API Client: frontend/src/services/api.ts -> Vite proxy (/api -> 127.0.0.1:8000) or Nginx (/api/ -> backend:8000)
          │
          ▼  HTTP/JSON (/api/v1)
FastAPI Backend (backend/app/main.py)
  ├── Routes: health, memories, conflicts, query, insights (dashboard, graph, timeline, demo, evaluations)
  ├── Extraction: FactExtractor -> GeminiExtractor (google-genai) OR FallbackExtractor -> anti-hallucination guards
  ├── Temporal & Normalization: normalizer.py, temporal/resolver.py, temporal/validity.py
  ├── Conflict & Dependency Engine:
  │     ├── matcher.py (deterministic + all-MiniLM-L6-v2 similarity)
  │     ├── classifier.py (pure 7-way deterministic classifier)
  │     ├── state_transition.py (atomic DB updates + ConflictRecord audit)
  │     ├── dependency_tracker.py (automatic DEPENDS_ON linking + multi-hop BFS NEEDS_REVIEW propagation)
  │     └── manual_resolution.py (ACCEPT_INCOMING, REJECT_INCOMING, MARK_COEXIST)
  ├── Provenance & Confidence: provenance/tracker.py, provenance/confidence.py
  └── Retrieval & QA: QueryUnderstandingService (8 intents) -> HybridRetriever (9 weighted signals) -> GroundedQAService
          │
          ▼  SQLAlchemy 2.0 ORM
Database (SQLite memorymesh.db locally | PostgreSQL 16 in docker-compose.yml)
  └── 7 Tables: entities, sources, memories, memory_provenances, memory_relationships, conflict_records, evaluation_runs
```

### Repository Layout & Key Modules
- **Backend Entry & Config:** `backend/app/main.py`, `backend/app/core/config.py`, `backend/app/core/enums.py`
- **Database & Models:** `backend/app/database/session.py`, `backend/app/database/init_db.py`, `backend/app/models/memory.py`
- **API & Schemas:** `backend/app/api/router.py`, `backend/app/api/serializers.py`, `backend/app/api/routes/{health,memories,conflicts,query,insights}.py`, `backend/app/schemas/{health,memory,conflict,query,insights}.py`
- **Services:**
  - Extraction: `backend/app/services/extraction/{base,extractor,gemini_provider,fallback_provider}.py`
  - Temporal: `backend/app/services/temporal/{resolver,validity}.py`
  - Normalization: `backend/app/utils/normalizer.py`
  - Conflict & Dependencies: `backend/app/services/conflict_engine/{matcher,classifier,state_transition,dependency_tracker,manual_resolution,ingestion}.py`
  - Provenance & Confidence: `backend/app/services/provenance/{tracker,confidence}.py`
  - Retrieval & QA: `backend/app/services/retrieval/{embedder,query_understanding,retriever,qa_synthesizer}.py`
- **Frontend:** `frontend/src/{App,main,index.css}.tsx`, `frontend/src/services/api.ts`, `frontend/src/types/memory.ts`, `frontend/src/context/ThemeContext.tsx`, `frontend/src/components/{AppShellLayout,MemoryDetailDrawer,StatusBadges}.tsx`, `frontend/src/graph/MemoryFlowGraph.tsx`, `frontend/src/timeline/TimelineView.tsx`, `frontend/src/pages/*.tsx`
- **Evaluation:** `evaluation/run_evaluation.py`, `evaluation/test_cases.json`, `evaluation/results/milestone3_eval_latest.json`
- **Deployment Config:** `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, `.env.production.example`, `backend/.env.production.example`, `frontend/.env.production.example`

---

## 2. Actual Implemented Functionality

### Backend & Core Engine
- **Database Schema (`backend/app/models/memory.py`):** 7 SQLAlchemy 2.0 tables with composite indexes (`ix_memories_lookup`, `ix_memories_temporal`, `ix_rel_source`, `ix_rel_target`, `ix_conflicts_state`) and SQLite WAL + `PRAGMA foreign_keys=ON` (`backend/app/database/session.py`).
- **Hybrid Fact Extraction (`backend/app/services/extraction/`):**
  - `GeminiExtractor` uses `google-genai==1.66.0` with structured JSON schema `_GeminiExtractionBatch` (`temperature=0.0`).
  - `FallbackExtractor` uses deterministic regex/keyword splitting (`_split_sentences`, `_split_compound_values`, migration/deployment/attribute/uses patterns, date prefix/range/suffix extraction, hedging detection).
  - `FactExtractor` enforces anti-hallucination guards: `_ground_evidence` rejects fabricated quotes not appearing verbatim in `raw_text`; `has_temporal_expression` strips invented `valid_from_raw`/`valid_to_raw` when no date exists in input; `detect_hedging` overrides overconfident LLM certainty flags and caps `extraction_confidence <= 0.55` for `UNCERTAIN`.
- **Canonicalization & Bi-Temporal Logic (`normalizer.py`, `temporal/`):**
  - `canonicalize_entity` folds sub-services (e.g., `"The Atlas admin service"` -> `project_atlas` + `context={"service": "admin_service"}`).
  - `canonicalize_attribute` maps synonyms (`framework`/`web_framework`/`tech_stack` -> `backend_framework`; `db`/`datastore` -> `database`; `deployed_on`/`hosting`/`platform` -> `deployment`).
  - `canonicalize_value` normalizes equivalents (`Postgres DB` -> `postgresql`, `Node.js` -> `nodejs`, `k8s` -> `kubernetes`).
  - `resolve_claim_temporality` resolves ISO dates, Month-Day-Year, Day-Month-Year, Month-Year, year ranges (`from 2024 to 2025` -> `[2024-01-01, 2025-01-01)`), and relative dates (`today`, `yesterday`, `tomorrow`, `last week`, `next week`, `N days ago`, `in N days`) strictly from explicit `reference_date` (never falls back to machine clock).
- **7-Way Conflict Classifier & Atomic State Transitions (`classifier.py`, `state_transition.py`, `ingestion.py`):**
  - Idempotent replay detection (`idempotency_key` or identical `(source_type, source_name, raw_text, explicit reported_at)`).
  - Pure stateless `classify_conflict` handles: `REJECT` (source reliability `< 0.45` or non-uncertain confidence `< 0.30`), `DUPLICATE_MERGE` (Noisy-OR confidence boost + corroborating provenance), `REVIEW` (hedged/uncertain, future-dated, or low-confidence contradiction), `COEXIST` (distinct `context_key` + `COEXISTS_WITH`), `INSERT` (novel or non-overlapping closed historical), `SUPERSEDE` (marks prior `HISTORICAL` with `valid_to`, adds `SUPERSEDES`), and `CONTRADICT` (marks incoming `DISPUTED`, `OPEN` conflict, `CONFLICTS_WITH`).
  - Wrapped in single-transaction `db.commit()` / `db.rollback()` inside `IngestionService.ingest`.
- **Dependency Linking & Propagation (`dependency_tracker.py`):**
  - Order-independent `link_automatic_dependencies` creates `DEPENDS_ON` edges for `ATTRIBUTE_DEPENDENCIES` (`deployment -> {backend_framework, runtime_version, runtime_language}`, `backend_framework -> {runtime_language, runtime_version}`, `cache -> {backend_framework}`).
  - `propagate_supersession_dependencies` runs cycle-safe BFS on `SUPERSEDE` (and manual `ACCEPT_INCOMING`), flips downstream active memories to `NEEDS_REVIEW` without altering values/provenance, links 1-hop dependents to the replacement memory, and opens `ConflictRecord` alerts (`detected_relationship="UPSTREAM_DEPENDENCY_CHANGED"`).
- **Manual Conflict Resolution (`manual_resolution.py`):**
  - Transactional `ACCEPT_INCOMING`, `REJECT_INCOMING`, and `MARK_COEXIST` (validating distinct `coexist_context`), returning `409` on double resolution and `400` on invalid context/no incoming memory, while attaching manual provenance (`SourceType.MANUAL`).
- **Retrieval & Grounded QA (`query_understanding.py`, `retriever.py`, `qa_synthesizer.py`):**
  - `QueryUnderstandingService`: deterministic parsing into 8 `QueryIntent` values (`CURRENT_STATE`, `HISTORICAL_STATE`, `FACT_LOOKUP`, `EXPLANATION`, `CONFLICT_STATUS`, `SOURCE_LOOKUP`, `COMPARISON`, `UNKNOWN`), entity/alias DB matching, context & temporal constraint detection (`before`, `after`, `on/at/as of/in/during`).
  - `HybridRetriever`: 9 configurable weighted signals (`semantic_relevance`, `entity_match`, `attribute_match`, `context_match`, `temporal_validity`, `confidence`, `verification_status`, `source_reliability`, `corroboration`) using `all-MiniLM-L6-v2` (384-d) or deterministic hash fallback.
  - `GroundedQAService`: deterministic grounded answers with `[memory_id]` citations, explicit `limitations`, causal-rationale hallucination guard (`CAUSAL_REASON_RE`), conflict disclosure, and optional Gemini phrasing (`_try_gemini_formulation`).

### Frontend (`frontend/src/`)
- **All 8 routes active:** Dashboard (`/`), Ask MemoryMesh (`/ask`), Memory Explorer (`/memories`), Ingest (`/ingest`), Timeline (`/timeline`), Conflict Resolution Center (`/conflicts`), Memory & Provenance Graph (`/graph`), Evaluation Dashboard (`/evaluation`), plus global `MemoryDetailDrawer` and Dark/Light `ThemeProvider`.
- **Real API integration:** All views call FastAPI `/api/v1/*` via `memoryApi` (`frontend/src/services/api.ts`) with TanStack Query caching/invalidation and clickable `[uuid]` citations in `AskMemoryMeshPage`.

---

## 3. Challenge Requirement Coverage Matrix

| Requirement | Status | Implementation References | Evidence & Notes |
| :--- | :--- | :--- | :--- |
| **Long-term memory persistence** | **WORKING** | `backend/app/models/memory.py`, `backend/app/database/{session,init_db}.py`, `backend/app/services/conflict_engine/ingestion.py` | 7 SQLAlchemy tables persisted to SQLite; verified surviving `uvicorn` process kill + restart on temp DB. |
| **Contradiction detection** | **WORKING** | `backend/app/services/conflict_engine/{matcher,classifier}.py` (`classify_conflict`, `find_candidate_memories`) | Detects direct contradictions (`CONTRADICT`/`DISPUTED`), hedged contradictions (`REVIEW`/`PENDING_REVIEW`), and transitions (`SUPERSEDE`). Verified in `test_conflict_engine.py` & `test_ingestion_pipeline_e2e.py`. |
| **Memory replacement & modification** | **WORKING** | `backend/app/services/conflict_engine/{state_transition,manual_resolution}.py` (`apply_classification_decision`, `ManualConflictResolver`) | `SUPERSEDE` preserves old memory as `HISTORICAL` with `valid_to` and links `SUPERSEDES`; manual resolution transitions states atomically with audit log. |
| **Context-aware coexistence** | **WORKING** | `backend/app/utils/normalizer.py` (`canonicalize_entity`, `canonicalize_context`), `classifier.py` (Gate 4 `COEXIST`), `retriever.py` | Isolates `service:admin_service`, `environment:staging`, `environment:production` via `COEXISTS_WITH`; returns `AMBIGUOUS_CONTEXT` when unscoped sub-contexts exist. |
| **Rejection of invalid claims** | **WORKING** | `classifier.py` (Gate 1 `REJECT`), `extractor.py` (`_ground_evidence`, `has_temporal_expression`), `qa_synthesizer.py` | Rejects `unverified_rumor` (`reliability=0.40 < 0.45`), discards vague/question inputs, strips hallucinated dates/quotes, refuses unsupported/future/causal-guessing QA. |
| **Temporal validity** | **WORKING** | `backend/app/services/temporal/{resolver,validity}.py` (`resolve_claim_temporality`, `intervals_overlap`, `is_valid_at`) | Half-open `[valid_from, valid_to)` intervals, `TemporalPrecision` tracking, explicit `reference_date` relative resolution, point-in-time `as_of` filtering. |
| **Source provenance** | **WORKING** | `backend/app/models/memory.py` (`Source`, `MemoryProvenance`), `backend/app/services/provenance/tracker.py`, `MemoryDetailDrawer.tsx` | Immutable `Source` records, multi-source corroboration via `MemoryProvenance`, full chain serialized in `/memories/{id}/detail` and `/query` `sources`. |
| **Confidence scoring** | **WORKING** | `backend/app/services/provenance/confidence.py` (`compute_effective_confidence`, `boost_corroborated_confidence`) | `clamp(extraction * reliability * certainty_multiplier)` + Noisy-OR corroboration boost capped at `0.99`; verified in `test_conflict_engine.py`. |
| **Dependency relationships** | **WORKING** | `backend/app/services/conflict_engine/dependency_tracker.py`, wired in `state_transition.py` & `manual_resolution.py` | Automatic `DEPENDS_ON` linking + cycle-safe multi-hop BFS `NEEDS_REVIEW` propagation + `UPSTREAM_DEPENDENCY_CHANGED` open alerts. Verified in `test_dependency_propagation.py` and live temp-DB probe. *(Note: `README.md` wrongly states this is disabled, and stale `backend/memorymesh.db` lacks edges until reloaded.)* |
| **Memory graph** | **WORKING** | `backend/app/api/routes/insights.py` (`get_memory_graph`), `frontend/src/graph/MemoryFlowGraph.tsx`, `MemoryGraphPage.tsx` | Interactive `@xyflow/react` graph rendering Entity, Memory, Source nodes and `HAS_FACT`, `SUPPORTS`, `SUPERSEDES`, `COEXISTS_WITH`, `CONFLICTS_WITH`, `DEPENDS_ON` edges. *(Single-entity view at a time; legend omits `DEPENDS_ON` label.)* |
| **Context-aware retrieval** | **WORKING** | `backend/app/services/retrieval/{query_understanding,retriever,embedder}.py` | 8 intents, 9-signal weighted scoring, real `all-MiniLM-L6-v2` embeddings, strict context/entity/temporal scoping. Verified 22/22 in eval suite. |
| **Evidence-grounded answers** | **WORKING** | `backend/app/services/retrieval/qa_synthesizer.py` (`GroundedQAService`), `frontend/src/pages/AskMemoryMeshPage.tsx` | Cites `[memory_id]` links, separates observed evidence from reasoning summary, surfaces open conflicts and explicit `limitations`. |
| **Intentionally conflicting demo dataset** | **WORKING** | `backend/app/api/routes/insights.py` (`load_project_atlas_demo`), `evaluation/test_cases.json` | `POST /api/v1/demo/load` loads 5 Project Atlas events producing 7 memories (`CURRENT`, `HISTORICAL`, `NEEDS_REVIEW`, `PENDING_REVIEW`), 2 open conflicts; `test_cases.json` covers 10 events + 22 cases. |
| **Gemini LLM Extraction & QA Phrasing** | **PARTIAL / UNVERIFIED** | `backend/app/services/extraction/gemini_provider.py`, `backend/app/services/retrieval/qa_synthesizer.py` (`_try_gemini_formulation`) | Schema validation, failure handling, and anti-hallucination guards exist and pass mocked tests (`SimpleNamespace`), **but `GEMINI_API_KEY` is empty/unset**, so live Gemini calls were never executed or verified. |

---

## 4. Actual Test and Build Results

All results below were directly observed during this audit:

| Check | Execution Mode | Result | Observed Details |
| :--- | :--- | :--- | :--- |
| **Backend `pytest -v`** (`e:\SNH\backend`) | Standard Sandbox | **BLOCKED** | Hung at `test_health_endpoint` / `TestClient.__enter__`: `anyio` -> `asyncio.ProactorEventLoop._make_self_pipe` -> `socket.socketpair()` blocked by Windows sandbox socket/port restrictions. |
| **Backend `pytest -v`** (`e:\SNH\backend`) | Unsandboxed (`BypassSandbox: true`) | **PASS (37/37)** | `37 passed, 2 warnings in 48.98s` across all 9 test files (`test_conflict_engine.py`, `test_dependency_propagation.py`, `test_extraction_and_temporal.py`, `test_ingestion_pipeline_e2e.py`, `test_manual_conflict_resolution.py`, `test_milestone1_core.py`, `test_milestone4_backend_apis.py`, `test_retrieval_and_qa.py`, `test_retrieval_evaluation.py`). Uses real `all-MiniLM-L6-v2` weights from local HF cache; Gemini provider tests use mocked clients. |
| **Evaluation CLI** (`python evaluation/run_evaluation.py --backend sentence_transformers`) | Standard Sandbox | **PASS (22/22)** | `dataset_version: m3-retrieval-v1`, `embedding_backend: sentence_transformers`, `passed_count: 22`, `failed_count: 0`, `overall_pass_rate: 1.0`, `retrieval_precision: 0.9621`, `retrieval_recall: 1.0`, `current_state_accuracy: 1.0`, `historical_accuracy: 1.0`, `context_separation_accuracy: 1.0`, `conflict_disclosure_accuracy: 1.0`, `provenance_accuracy: 1.0`, `unsupported_rejection_rate: 1.0`, `avg_latency_ms: 42.191`, `p95_latency_ms: 66.791`. Runs with hardcoded `FallbackExtractor` and template QA. |
| **Frontend Build** (`npm run build` in `e:\SNH\frontend`) | Standard Sandbox | **PASS** | `tsc -b && vite build` exited `0` in `22.98s`. Output: `dist/index.html` (`0.55 kB`), `dist/assets/index-DsKTmWBN.css` (`50.46 kB`), `dist/assets/index-STDLWQNF.js` (`886.13 kB`; Vite warning for chunk `> 500 kB`). |
| **Frontend Tests** (`npm test` in `e:\SNH\frontend`) | Standard Sandbox | **FAIL (exit 1)** | `'vitest' is not recognized as an internal or external command` (`vitest` is not in `devDependencies`; no frontend test files exist). |
| **Live Backend + Frontend Integration** (`uvicorn :8000` + `vite :5173`) | Unsandboxed (sandbox blocked socket with `WinError 10013`) | **PASS** | `GET :8000/api/v1/health` -> `200` (`llm_provider: "fallback"`, `database: "ok"`, 7 tables); `GET :5173/` -> `200`; `GET :5173/api/v1/health` (Vite proxy) -> `200`; CORS `Access-Control-Allow-Origin: http://127.0.0.1:5173` verified; `POST :8000/api/v1/query` -> `200 SUPPORTED` with `[memory_id]` citation. |
| **Live DB Persistence & Dependency Propagation** (isolated temp SQLite, `uvicorn` restart) | Unsandboxed | **PASS** | `POST /demo/load` created 7 memories (`open_conflicts: 2`, `pending_review: 2`, `Render` as `NEEDS_REVIEW`, `3` `DEPENDS_ON` edges). Custom `POST /memories/ingest` (`"Project Atlas uses Redis."`) returned `extraction_method: "fallback"`, `resolution: "CONTRADICT"`. After killing and restarting `uvicorn` against the same DB, `GET /dashboard/summary` preserved all 8 memories, 6 sources, and 3 `DEPENDS_ON` edges. |
| **Gemini Live Check** | Env & Runtime Inspection | **INACTIVE / UNVERIFIED** | `backend/.env` has `LLM_PROVIDER=auto` and empty `GEMINI_API_KEY`; OS `GEMINI_API_KEY` is unset. Live `/api/v1/health` reports `llm_provider: "fallback"`; ingested rows record `extraction_method: "fallback"`. |
| **Docker Compose Validation** (`docker compose config`) | Standard Sandbox | **UNVERIFIED** | Blocked in sandbox (`Access is denied` reading `C:\Users\Omkar\.docker\config.json` and CLI plugin error); containers were not built or started. |

---

## 5. Missing or Partially Implemented Features

1. **Live Gemini API Verification & Open-Domain Extraction:** `GeminiExtractor` and `_try_gemini_formulation` are coded with strict schemas and fallback handling, but no `GEMINI_API_KEY` is present, so real LLM extraction on arbitrary natural language outside `FallbackExtractor`'s regex patterns has not been exercised.
2. **Gemini-Assisted Query Understanding:** `backend/app/services/retrieval/query_understanding.py` docstring states *"combining deterministic parsing with optional LLM refinement"*, yet `QueryUnderstandingService` is 100% deterministic regex/keyword logic with no LLM hook.
3. **Gemini Answer Post-Validation:** In `backend/app/services/retrieval/qa_synthesizer.py` (lines 84–96), when Gemini QA phrasing runs, `refined.answer` replaces the deterministic template answer directly without verifying that `[memory_id]` citations or uncertainty caveats were preserved.
4. **Evaluation with Live Gemini:** `evaluation/run_evaluation.py` (lines 64–76) hardcodes `llm_provider="fallback"` and `FallbackExtractor()`, so it only benchmarks deterministic extraction + hybrid retrieval + template QA.
5. **Frontend Automated Tests:** `frontend/package.json` defines `"test": "vitest run"`, but `vitest` is not installed and no frontend test files exist.

---

## 6. Known Bugs and Limitations

### Severity Classification

#### P0 — Blocks Submission or Breaks Core Functionality
- **None observed for core deterministic offline demo**, *provided* the demo database is freshly loaded (`Load Project Atlas Demo`) and offline/fallback mode is acceptable.
- *(Conditional P0 if judges test arbitrary phrasing or require live Gemini):* **`GEMINI_API_KEY` is empty in `backend/.env`**, so `LLM_PROVIDER=auto` runs `FallbackExtractor` instead of Gemini. Any non-standard sentence structure not matching `FallbackExtractor`'s 4 regex templates (`migrated/switched`, `is deployed on`, `<X>'s <attr> is <val>`, `uses/runs <val>`) returns `is_ambiguous=True` with 0 claims.

#### P1 — Important for Satisfying the Hackathon Problem Statement
1. **Gemini Unconfigured & Unverified (`backend/.env`):** `GEMINI_API_KEY` is blank; real Gemini API extraction and QA formulation have never been tested live (all tests use `SimpleNamespace` mocks).
2. **Stale Pre-Update `backend/memorymesh.db` on Disk:** Read-only SQLite inspection showed the existing `backend/memorymesh.db` has `Render` as `CURRENT`, `0` `DEPENDS_ON` edges, and `open_conflicts: 1`. Anyone inspecting the database right after startup without clicking **Load Project Atlas Demo** sees stale state missing dependency propagation.
3. **Misleading `README.md` Documentation (`README.md` lines 71–75):** States that downstream `DEPENDS_ON` propagation (`NEEDS_REVIEW`) and `docker-compose.yml` are "incomplete / deferred", contradicting the actual repository where both exist and `dependency_tracker.py` passes tests.
4. **Hardcoded `2026-12-01` Reference Date in Frontend (`AskMemoryMeshPage.tsx:77`, `IngestPage.tsx:64`):** `AskMemoryMeshPage.tsx` sends `reference_date: "2026-12-01T12:00:00Z"`. Because today is `2026-12-02`, queries referencing `2026-12-02` (or future real dates relative to `12-01`) trigger `bundle.future_date_unverified = True` in `retriever.py:292` and return `UNCERTAIN`.
5. **Saved `evaluation/results/milestone3_eval_latest.json` Uses `hash` Backend:** On-disk JSON shows `"embedding_backend": "hash"` (`avg_latency_ms: 21.571`), whereas `EvaluationPage.tsx` defaults to `sentence_transformers` (`avg_latency_ms: 42.191`).
6. **Container Deployment Unverified:** `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, and `frontend/nginx.conf` have not been built or smoke-tested against PostgreSQL in this environment.
7. **Broken `npm test` Script (`frontend/package.json:10`):** `vitest run` fails immediately because `vitest` is missing from `devDependencies`.

#### P2 — Optional Improvements (Can Be Skipped for Hackathon Submission)
1. **Query Parameter Typo in Dependency Test (`backend/tests/test_dependency_propagation.py:351`):** Passes `params={"state": "OPEN"}` instead of `resolution_state="OPEN"` (FastAPI ignores unknown param `state`; production frontend `api.ts:154` correctly sends `resolution_state`).
2. **Redis Categorized as `database` Instead of `cache` (`fallback_provider.py:18`, `dependency_tracker.py:27`):** `"Project Atlas uses Redis."` extracts `attribute="database"` (conflicting with PostgreSQL) rather than `attribute="cache"` unless phrased as `"Project Atlas's cache is Redis"`.
3. **Graph UI Minor Gaps (`MemoryGraphPage.tsx:185-190`, `MemoryFlowGraph.tsx`):** Graph shows one entity at a time with fixed grid coordinates; the sidebar Legend omits `DEPENDS_ON` even though `DEPENDS_ON` is in the relationship dropdown and rendered on the canvas.
4. **Timeline Dot Color for `NEEDS_REVIEW` (`TimelineView.tsx:36-38`):** Falls through to `bg-rose-400` (same color as `REJECTED`) instead of `bg-amber-400`.
5. **Fallback Hardcode in `retriever.py:473` & `matcher.py:85`:** `_populate_conflict_status` checks `m.attribute != "backend_framework"` when `interp.attribute` is `None`; `matcher.py` skips cross-attribute semantic scan whenever `deterministic_rows` is non-empty.
6. **Historical Query Edge Case When Transition Date Unknown (`retriever.py:399`):** A superseded `HISTORICAL` memory with `valid_to=None` remains matched by `is_valid_at(..., as_of)` for dates after supersession.
7. **Bundle Size & Missing DB Migrations:** Frontend JS bundle is `886.13 kB` (single chunk); DB initialization uses `Base.metadata.create_all` without Alembic migrations.

---

## 7. Deployment Readiness

- **Local Development Deployment (SQLite + Uvicorn + Vite):** **READY.** Verified end-to-end across backend (`:8000`), frontend (`:5173`), Vite `/api` proxy, CORS, and SQLite persistence across restarts. Note `frontend/dist/` is built and clean.
- **Docker Compose Deployment (`docker-compose.yml` + PostgreSQL 16 + Nginx):** **IMPLEMENTED STATICALLY, UNVERIFIED AT RUNTIME.**
  - `docker-compose.yml` wires `postgres:16-alpine`, `backend/Dockerfile` (`python:3.11-slim`, CPU PyTorch, pre-cached `all-MiniLM-L6-v2` in `/opt/hf_cache`, non-root `appuser`), and `frontend/Dockerfile` (`node:20-alpine` -> `nginx:1.27-alpine` proxying `/api/` to `backend:8000`).
  - `.dockerignore` properly excludes `**/*.db`, `**/.env`, `node_modules`, and `dist`.
  - No `docker compose up --build` run has been verified yet in this environment.

---

## 8. Minimal Remaining Tasks

Focus strictly on P0/essential P1 items needed for a clean, honest hackathon submission:

1. **Configure & Smoke-Test Live `GEMINI_API_KEY` (P1 — Critical if live Gemini demo is expected):** Add a valid `GEMINI_API_KEY` to `backend/.env`, restart backend, confirm `/api/v1/health` shows `"llm_provider": "gemini"`, and test 1 ingestion + 1 query live. *(Do NOT commit `backend/.env`.)*
2. **Refresh `backend/memorymesh.db` & `milestone3_eval_latest.json` (P1):** Run `POST /api/v1/demo/load` so the local DB reflects current `NEEDS_REVIEW` + `DEPENDS_ON` behavior, and re-run `python evaluation/run_evaluation.py --backend sentence_transformers --save` so the saved report matches `sentence_transformers`.
3. **Update `README.md` Accuracy (P1):** Update the "Known Incomplete / Deferred Features" section so it accurately reflects implemented `DEPENDS_ON` propagation, existing `docker-compose.yml`, and current verification/Gemini status.
4. **Fix `AskMemoryMeshPage.tsx` / `IngestPage.tsx` Default Reference Date (P1 — Optional 2-line fix if live non-demo dates will be tested):** Use current UTC ISO timestamp or make `reference_date` optional/user-editable when asking live questions outside the `2026-12-01` demo dataset.
5. **Fix or Remove Broken `npm test` / Verify Docker Compose (P1):** Either run `docker compose up -d --build` once to confirm container startup (if submitting Dockerized) or document local execution clearly; remove or guard the broken `"test": "vitest run"` script if not installing `vitest`.

---

## 9. Recommended Execution Order

1. **Supply `GEMINI_API_KEY` in `backend/.env`** (if Gemini mode is desired for judging; keep `LLM_PROVIDER=auto` so fallback still protects against transient API outages).
2. **Fix `README.md`** (remove stale claims that `DEPENDS_ON` propagation and `docker-compose.yml` are deferred, and clearly state fallback vs Gemini requirements). *(Optional: update `AskMemoryMeshPage.tsx` reference date handling if testing dates after `2026-12-01`.)*
3. **Refresh the saved evaluation artifact** using real `all-MiniLM-L6-v2` embeddings:
   `python evaluation/run_evaluation.py --backend sentence_transformers --save`
4. **Run full verification gates** after those final touches:
   - `backend`: `pytest -v`
   - `frontend`: `npm run build`
5. **Start backend & frontend**, click **Load Project Atlas Demo** (which refreshes `backend/memorymesh.db` with `DEPENDS_ON` + `NEEDS_REVIEW`), and rehearse the 2-minute judge walkthrough.
6. **Optional (only if Docker submission is required):** Run `docker compose up -d --build` and probe `http://127.0.0.1:3000/api/v1/health`.

---

## 10. Exact Commands to Run the Project Locally

### Terminal 1 — Backend (FastAPI on Port 8000)
```powershell
cd e:\SNH\backend
copy .env.example .env   # Already exists; optionally add GEMINI_API_KEY=...
uvicorn app.main:app --reload
```
- API Docs: `http://127.0.0.1:8000/docs`
- Health Check: `http://127.0.0.1:8000/api/v1/health`

### Terminal 2 — Frontend (React + Vite on Port 5173)
```powershell
cd e:\SNH\frontend
copy .env.example .env   # Already exists (VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1)
npm install
npm run dev
```
- Web UI: `http://127.0.0.1:5173`

### Verification & Benchmark Commands
```powershell
# 1. Run all 37 backend tests
cd e:\SNH\backend
pytest -v

# 2. Run controlled 22-case evaluation suite with real all-MiniLM-L6-v2 embeddings and save JSON report
cd e:\SNH
python evaluation/run_evaluation.py --backend sentence_transformers --save

# 3. Typecheck and build frontend production bundle
cd e:\SNH\frontend
npm run build
```

### Containerized Stack (Not Yet Executed in This Audit)
```powershell
cd e:\SNH
copy .env.production.example .env
docker compose up -d --build
```
- Containerized Web UI: `http://127.0.0.1:3000`


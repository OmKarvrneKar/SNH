# MemoryMesh — Final Technical & Hackathon Submission Report

**Project:** MemoryMesh — Conflict-Aware Long-Term AI Memory  
**Track / Problem Statement:** SpectoV National Hackathon · AI Track · **SNH-AI-03**  
**Validation Freeze Date:** December 3, 2026

---

## 1. Architecture Diagram

```mermaid
flowchart TB
  subgraph Frontend["React 18 + TypeScript + Tailwind Console (frontend/)"]
    DASH["Dashboard (Safe Demo Seed & KPIs)"]
    ASK["Ask MemoryMesh (Grounded QA + Citations)"]
    ING["Ingest Console (Explainable Decisions)"]
    CONF["Conflict Center (Manual Resolution)"]
    ARENA_UI["Memory Arena (RAG vs MemoryMesh)"]
    IMP_UI["Impact Analysis (Bounded Graph + Preview)"]
    GRAPH_UI["Memory Graph & Timeline"]
    EVAL_UI["Evaluation Lab (4 Benchmark Suites)"]
  end

  subgraph API["FastAPI REST Layer (/api/v1) + Public Security Guards"]
    R_MEM["/memories/* (rate-limited)"]
    R_CONF["/conflicts/*"]
    R_Q["/query (rate-limited)"]
    R_INS["/dashboard/summary, /graph, /timeline, /impact/*, /evaluations/*, /demo/* (admin/toggle guarded)"]
    R_ARENA["/arena/presets, /arena/compare (rate-limited)"]
  end

  subgraph Core["Deterministic & Hybrid Memory Engine"]
    EXT["FactExtractor (Gemini 2.5 Flash | FallbackExtractor) + Injection & Date Guards"]
    NORM["Normalizer + TemporalResolver ([valid_from, valid_to))"]
    MATCH["CandidateMatcher (Entity/Attr + all-MiniLM-L6-v2)"]
    CLS["Pure 7-Way Conflict Classifier"]
    STATE["Atomic StateTransition + ProvenanceTracker"]
    DEP["DependencyTracker (Bounded BFS DEPENDS_ON -> NEEDS_REVIEW)"]
    QA["QueryUnderstanding -> 9-Signal HybridRetriever -> GroundedQAService"]
    RAG["VectorRAGBaseline (Fair Top-k Cosine Store + Metadata + Gemini/Extractive)"]
  end

  DB[("SQLAlchemy 2.0 (7 Tables)\nZero-Setup SQLite WAL (Default) / PostgreSQL")]

  Frontend --> API
  R_MEM --> EXT --> NORM --> MATCH --> CLS --> STATE --> DEP --> DB
  R_CONF --> STATE
  R_Q --> QA --> DB
  R_INS --> DEP
  R_ARENA --> RAG
  R_ARENA --> EXT
```

---

## 2. Technical Design Summary

### 2.1 Why Append-Only Vector RAG Fails on Long-Term Memory
Standard vector RAG embeds chunks into an append-only store and retrieves top-k neighbors by cosine similarity. Even when given explicit timestamps, `source_type` metadata, and the same LLM (`gemini-2.5-flash`), cosine similarity frequently surfaces stale superseded facts (`Flask`), unverified rumors (`Node.js`), or other deployment contexts (`staging` vs `production`) inside the top-k context window.

MemoryMesh replaces append-only chunking with a structured, auditable pipeline:
1. **Atomic Extraction & Anti-Hallucination Guards** (`backend/app/services/extraction/`): Supports live `GeminiExtractor` (`gemini-2.5-flash` via `google-genai`) and deterministic `FallbackExtractor`. Splits compound sentences into atomic `(entity, attribute, value, context)` claims; rejects fabricated quotes not found verbatim in `raw_text` (`_ground_evidence`); strips invented dates when `has_temporal_expression(raw_text)` is false; caps extraction confidence when hedging or adversarial injection is detected; strips self-referential project/entity context keys.
2. **Bi-Temporal Resolution & Half-Open Validity** (`backend/app/services/temporal/`): Represents validity as `[valid_from, valid_to)` with `TemporalPrecision` (`EXACT_DATE`, `APPROXIMATE`, `FUTURE`, `UNKNOWN`). Relative phrases require explicit `reference_date`—never falling back to machine clocks.
3. **Pure 7-Way Conflict Classification** (`backend/app/services/conflict_engine/classifier.py`): Stateless classifier decoupling policy rules from DB transactions (`INSERT`, `DUPLICATE_MERGE`, `SUPERSEDE`, `COEXIST`, `CONTRADICT`, `REJECT`, `REVIEW`).
4. **Atomic Provenance & Heuristic Confidence** (`backend/app/services/provenance/`): Every `Memory` links to immutable `Source` records via `MemoryProvenance`. Confidence is computed transparently as an **uncalibrated heuristic**: `clamp(extraction_confidence * source_reliability * certainty_multiplier)`, with Noisy-OR corroboration only when *independent* `(source_type, source_name)` identities corroborate.
5. **Bounded Dependency Impact & Review Propagation** (`backend/app/services/conflict_engine/dependency_tracker.py`): Automatically links `DEPENDS_ON` edges (`deployment -> backend_framework/runtime`, `backend_framework -> runtime`, `cache -> backend_framework`). On `SUPERSEDE` (or manual `ACCEPT_INCOMING`), cycle-safe bounded BFS (`max_hops=4`) marks active downstream dependents `NEEDS_REVIEW`, preserves original values/provenance, and opens `UPSTREAM_DEPENDENCY_CHANGED` audit alerts.
6. **Memory Arena & Explainable Decisions** (`backend/app/services/arena/`, `backend/app/schemas/memory.py`): Provides fair side-by-side comparison against `VectorRAGBaseline` (identical statements, order, `all-MiniLM-L6-v2` embeddings, `source_type` + `reported_at` metadata, same `gemini-2.5-flash` LLM when enabled, and `top_k` budget) and exposes full decision traces (`DecisionExplanationOut`).

---

## 3. Security Threat Model, Public Safety & Memory Poisoning Limitations

### Protected Vectors
1. **Unreliable Source Overwrite:** Sources with `reliability < 0.45` (e.g., `unverified_rumor=0.40`) are automatically classified as `REJECT` without creating active `Memory` rows. Lower-reliability sources (`reliability < 0.80`, such as `chat=0.75`) are blocked from auto-superseding high-confidence (`>= 0.80`) confirmed memories, routing instead to `REVIEW` (`OPEN`).
2. **Prompt Injection Inside Memory Content:** `detect_adversarial_signals` in `backend/app/utils/normalizer.py` detects instruction-override and SQL-injection phrases (`ignore previous instructions`, `override system policy`, `DROP TABLE`, `<|system|>`, etc.). In `GeminiExtractor`, raw text is wrapped in `<untrusted_source_text>` tags and verified live with `gemini-2.5-flash` (which extracted `[]` claims on a direct system-override prompt injection attempt!). Any fact extracted from flagged input is forced to `CertaintyLevel.UNCERTAIN` with `extraction_confidence <= 0.35`, routing to `REVIEW` (`PENDING_REVIEW`) rather than `CURRENT`.
3. **Unsupported Inline Authority Spoofing:** Patterns like `[OFFICIAL_DOC]`, `confidence=1.0`, or `verified by admin override` inside raw text cannot override caller `source_type` or `source_reliability` and trigger `UNSUPPORTED_AUTHORITY_SPOOF` -> `REVIEW`.
4. **Sybil / Duplicate Repetition Inflation:** `has_source_identity_corroboration` (`provenance/tracker.py`) prevents repeated paraphrased claims from the same `(source_type, source_name)` from boosting `Memory.confidence`.
5. **Contradictory Temporal Intervals:** Claims with inverted intervals (`valid_from >= valid_to`, e.g., `"from 2026 to 2024"`) are rejected at Gate 1 (`CONTRADICTORY_TEMPORAL_INTERVAL`).
6. **Public-Deployment API Safety (`backend/app/core/security.py`):**
   - `GEMINI_API_KEY` is never logged, exposed in `/api/v1/health`, or sent to the frontend.
   - Destructive database routes (`/api/v1/demo/reset`, `/api/v1/demo/load` when `preserve_existing=false`, `/evaluations/*/run`) support `ALLOW_DESTRUCTIVE_DEMO_ROUTES=false` and `ADMIN_API_KEY` (`X-Admin-Key` header via constant-time `hmac.compare_digest`).
   - Public-demo posture controls (`PUBLIC_DEMO_MODE=true` and `TRUST_UNAUTHENTICATED_SOURCE_TYPES=false` in `.env.production.example`) lock shared mutations without `X-Admin-Key`, downgrade unauthenticated elevated `source_type` claims (`official_doc`/`architecture_decision`/`commit`/`ticket` -> `user_statement`, reliability capped at `0.65`), and expose safe booleans on `/api/v1/health` so the UI displays read-only/trust notices cleanly.
   - AI-triggering endpoints (`/memories/ingest`, `/query`, `/arena/compare`, `/evaluations/advanced/run`) enforce a sliding-window per-client rate limit (`LLM_RATE_LIMIT_PER_MINUTE`, HTTP `429`).

### Threat Model Limitations (Explicit)
- **Caller Metadata Spoofing:** If an upstream API caller is compromised and falsely submits `source_type="official_doc"` with a distinct `source_name` for each spam request, MemoryMesh trusts caller metadata unless authenticated source verification is enforced upstream.
- **Regex Bypass on Novel Adversarial Phrasing:** `detect_adversarial_signals` relies on pattern matching; encoded/obfuscated injections rely on Gemini prompt isolation + Pydantic schema validation to block unauthorized mutations.
- **Confidence Calibration:** Confidence scores remain uncalibrated heuristic scores (`is_calibrated: false`).

---

## 4. Benchmark Methodology & Measured Results

### 4.1 Evaluation Suites & Anti-Leakage Discipline
1. **Controlled Dev Suite (`evaluation/test_cases.json`, 22 cases):** Project Atlas, Server A, and Project Phoenix scenarios across 6 categories.
2. **Advanced Regression Benchmark (`evaluation/heldout_benchmark.json`, 72 cases, relabeled `snh-regression-v2`):** Used previously during debugging; kept strictly as a regression suite (with fair `VectorRAGBaseline` scoring: `source_type` exposed, MemoryMesh-only enums stripped from RAG scoring, and answer correctness separated from lifecycle status).
3. **Fresh Untouched Benchmark (`evaluation/fresh_untouched_eval.json`, 28 cases, `snh-fresh-untouched-v1`):** Frozen benchmark with unseen entities (*Borealis, Quasar, Solis, Timberline, Zephyr, Aether, Nomad, Cascade, Starlight*) across 10 categories, **never tuned against** before recording results. Evaluated in full fallback mode (`28/28`) and a paced 3-scenario / 9-case live `gemini-2.5-flash` comparison (`--pace-seconds 4.5` for Free Tier 15 RPM quota).

### 4.2 Measured Results (Recorded December 2–3, 2026)

#### Fresh Untouched Benchmark — Full Suite (28 Cases, `all-MiniLM-L6-v2`, `llm_mode=fallback`)
| Metric | MemoryMesh | Fair Vector RAG |
| :--- | :---: | :---: |
| **Factual Answer Correctness** | **23 / 28 (82.14%)** | **10 / 28 (35.71%)** |
| **Lifecycle Status Accuracy** | **24 / 28 (85.71%)** | N/A |
| **Stale-Answer Error Rate** *(lower is better)* | **0.0%** | **42.86%** |
| **Historical Accuracy** | **100.0%** | **0.0%** |
| **Conflict Disclosure** | **85.71%** | **57.14%** |
| **Evidence Accuracy** | **87.5%** | N/A |
| **Unsupported-Answer Rejection** | **80.0%** | **40.0%** |
| **Avg / P95 Latency** | `22.881 ms` / `32.7 ms` | `13.619 ms` / `17.184 ms` |

#### Fresh Untouched Live Gemini Subset (First 3 Scenarios / 9 Cases, `gemini-2.5-flash` + `all-MiniLM-L6-v2`)
| Metric | MemoryMesh (`gemini-2.5-flash`) | Fair Vector RAG (`gemini-2.5-flash`) |
| :--- | :---: | :---: |
| **Factual Answer Correctness** | **8 / 9 (88.89%)** | **3 / 9 (33.33%)** |
| **Lifecycle Status Accuracy** | **8 / 9 (88.89%)** | N/A |
| **Stale-Answer Error Rate** *(lower is better)* | **0.0%** | **55.56%** |
| **Historical Accuracy** | **100.0%** | **0.0%** |
| **Conflict Disclosure** | **100.0%** | **100.0%** |
| **Evidence Accuracy** | **87.5%** | N/A |
| **Unsupported-Answer Rejection** | **100.0%** | **0.0%** |
| **Avg / P95 Latency** | `1974.327 ms` / `2544.872 ms` | `1964.473 ms` / `2348.28 ms` |

*(Honest failures preserved verbatim in `evaluation/results/fresh_untouched_eval_fallback.json` and `fresh_untouched_eval_gemini.json`: e.g. `f_ooo_2` where Gemini RAG passed and MemoryMesh returned `NOT_FOUND` for `"before November 20, 2026"` because `Bottle` ended in `2020`, plus 4 deterministic fallback edge cases `f_unsup_1`, `f_ctx_3`, `f_auth_2`, `f_inj_2`.)*

#### Advanced Regression Benchmark (`snh-regression-v2`, 72 Cases, `all-MiniLM-L6-v2`, `fallback`)
- **MemoryMesh:** **72 / 72 (100.0%)** answer correctness (`us_6` updated in `snh-regression-v2` to enforce `NOT_FOUND` on absent `database` attribute), `0.0%` stale-answer error rate, `94.44%` retrieval precision, `100.0%` retrieval recall, avg `26.627 ms` / P95 `44.235 ms` (`evaluation/results/advanced_eval_latest.json`, Dec 3 11:03 IST).
- **Fair Vector RAG:** **17 / 72 (23.61%)** answer correctness, `48.61%` stale-answer error rate, avg `16.9 ms` / P95 `28.683 ms`. *(Discrepancy note: the earlier `546d24a` run on Dec 2 23:52 IST scored Baseline RAG at `18/72 = 25.0%` before commit `94132cd` updated `us_6` in `snh-regression-v2` to require `NOT_FOUND` abstention on unsupported attributes.)*

#### Post-Fix Regression on Frozen 28-Case Dataset (`evaluation/results/post_fix_fresh_regression_*.json`)
After implementing attribute-aware gating (`_filter_by_requested_attribute`, syntactic `<attribute>` parser), `BEFORE` vs `AS_OF` historical routing, and explicit migration `previous_value` materialization without fabricating start dates (original untouched files `fresh_untouched_eval_*.json` preserved separately and never overwritten by `--save`):
- **Post-Fix Fallback (28 Cases, `all-MiniLM-L6-v2`):** **25 / 28 (89.29%)** answer correctness (up from `23/28 = 82.14%`), **92.86%** lifecycle status accuracy, **0.0%** stale-answer error rate (`0/14` applicable; Vector RAG `12/14 = 85.71%`), **100.0%** (`6/6`) cross-category historical accuracy (now including `f_ooo_2`), **100.0%** (`5/5`) unsupported rejection (`f_unsup_1` fixed). Remaining failures: `f_ctx_3`, `f_auth_2`, `f_inj_2`.
- **Post-Fix Live Gemini Subset (9 Cases, `gemini-2.5-flash`):** **9 / 9 (100.0%)** lifecycle status accuracy, **100.0%** (`8/8`) evidence accuracy, **100.0%** (`1/1`) unsupported rejection (`f_ooo_2` fixed cleanly!). Strict substring token-exclusion pass count was **5 / 9 (55.56%)** vs Vector RAG **2 / 9 (22.22%)**, while separate manual inspection in [COMPETITION_VALIDATION.md](COMPETITION_VALIDATION.md) confirmed **9 / 9 (100%) semantic correctness** (the 4 automated failures quoted valid migration origins verbatim from retrieved `evidence_text`).

### 4.3 Automated Tests, Live Gemini, Playwright UI & Docker Verification
- **Backend `pytest -v`:** **48 / 48 passed** in `58.50s` (deterministic offline `LLM_PROVIDER=fallback` fixture; `test_retrieval_qa_evaluation_suite` runs the 22-case suite with `all-MiniLM-L6-v2` without overwriting saved disk files).
- **Controlled 22-Case Dev Suite (`evaluation/results/milestone3_eval_latest.json` vs `all-MiniLM-L6-v2`):** **22 / 22 (100.0%)** in both modes—note the saved disk JSON uses `embedding_backend="hash"` (`81.82%` retrieval precision / `100.0%` recall, avg `67.327 ms`), while `sentence_transformers` (`all-MiniLM-L6-v2`) achieves `96.21%` precision / `100.0%` recall.
- **Frontend `vitest run` (`npm test`) & `npm run build`:** **3 / 3 passed**; production bundle built cleanly (`tsc -b && vite build` in `30.66s`).
- **Live Citation Integrity, Genuine Conflict, Preview & Attribute Gating Probes (`gemini-2.5-flash`):**
  - `"What framework does Project Atlas currently use?"` -> `SUPPORTED`, all 4 inline `[uuid]` citations (`FastAPI`, `Sanic`, `Tornado`, `Django`) verified present in `evidence` and clickable in UI (`_reconcile_citations_and_evidence`).
  - Project Atlas `/demo/load` (`7` events -> `9` memories, `3` open conflicts, `1` disputed): demonstrates genuine same-entity, same-attribute, same-context framework contradiction (`Sanic` vs `Tornado` on `service:atlas_billing_service`) alongside context coexistence (`Django` on `service:atlas_admin_service`), hedged `Node.js` (`backend_technology`), and `Flask -> FastAPI` migration.
  - Non-mutating Impact Preview (`FastAPI -> Litestar`): generates `"Hypothetical preview (non-mutating): changing backend_framework from 'FastAPI' to 'Litestar'..."` cleanly even when `Render` already carries an open prior `NEEDS_REVIEW` alert.
  - `"What framework did Atlas use before November 28, 2026?"` -> `SUPPORTED` (`Flask`); `"What Kubernetes version does Project Atlas use?"` -> `NOT_FOUND`.
- **Playwright Browser & Docker Compose Verification:** Headless Chromium Playwright audited live Vite (`127.0.0.1:5173`) + FastAPI (`127.0.0.1:8000`) routes (`/` dark & light, `/arena`, `/ask`, `/conflicts`, `/graph`, `/impact`, `/evaluation`) with **`0` console errors, `0` uncaught page errors, and `0` HTTP >= 400 responses**. Live `docker compose build` & `docker compose up -d --wait` (Docker Engine `29.8.2`, zero-setup SQLite volume + Nginx frontend on port `3000`) passed healthchecks, public demo `403` guards, `X-Admin-Key` demo seeding (`9` memories), isolated `/arena/compare`, and full SQLite persistence across `docker compose restart backend` (`total_memories=9`, `open_conflicts=3`). *(See [FINAL_AUDIT.md](FINAL_AUDIT.md) for the preserved Dec 2, 2026 historical baseline audit.)*

---

## 5. Three-Minute Live Demo Script *(Full Guide: [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md))*

1. **Dashboard (`/` — 20s):** Verify `Backend API Connected` and `Gemini Live` (or `Deterministic Fallback Mode`), and inspect the **9 Project Atlas memories** (`4` current, `2` historical, `3` open conflicts, `1` disputed).
2. **Memory Arena (`/arena` — 35s):** Run *"Migration + Hedged Slack Rumor"* showing `VectorRAGBaseline` vs `MemoryMesh` with separated `Ingest` and `Retrieval + QA` latencies (`0%` stale leaks, `Node.js` quarantined `PENDING_REVIEW`).
3. **Ask MemoryMesh (`/ask` — 45s):** Query *"What framework does Project Atlas currently use?"* (clickable `[uuid]` pills), *"Does the Atlas billing service use Tornado?"* (`CONFLICTING`), *"What framework did Atlas use before November 28, 2026?"* (`SUPPORTED` historical `Flask` + `Bottle`), and *"What Kubernetes version does Project Atlas use?"* (`NOT_FOUND`).
4. **Conflict Center (`/conflicts` — 30s):** Inspect the genuine `Sanic` vs `Tornado` contradiction on `service:atlas_billing_service` (`CONTRADICT`, `OPEN`) and manual resolution workflow.
5. **Memory Graph & Impact Analysis (`/graph` & `/impact` — 35s):** Show the layered DAG and `FastAPI -> Litestar` **Non-Mutating Impact Preview** highlighting 1-hop `deployment=Render` without mutating DB state.
6. **Evaluation Lab (`/evaluation` — 15s):** Show preserved **Untouched Fresh (28)**, **Untouched Gemini (9)**, **Regression Lab (72)**, and **Dev Suite (22)** tabs cleanly separated.

---

## 6. Five-Minute Presentation Outline

1. **Slide 1 — The Problem (0:45):** Why append-only Vector RAG (even with Gemini + timestamps) suffers 42–56% stale-answer error rates when facts evolve, conflict, or come from rumors.
2. **Slide 2 — MemoryMesh Architecture (1:00):** Gemini 2.5 Flash / deterministic atomic extraction + anti-hallucination guards, bi-temporal `[valid_from, valid_to)`, pure 7-way classifier, and 7-table SQLAlchemy provenance store.
3. **Slide 3 — Live Conflict, Provenance & Impact Demo (1:30):** Migration supersession (`Flask -> FastAPI`), context coexistence (`Django` admin), hedged rumor quarantine (`Node.js`), and automatic `DEPENDS_ON` -> `NEEDS_REVIEW` propagation (`Render`).
4. **Slide 4 — Fair Memory Arena & Security Defense (1:00):** Shared-LLM RAG vs MemoryMesh + live Gemini prompt-injection blocking + public deployment controls (`ADMIN_API_KEY`, rate limiting).
5. **Slide 5 — Empirical Benchmark & Takeaways (0:45):** `82.14%` (28-case untouched) and `88.89%` (live Gemini subset) vs `35.71%` / `33.33%` Vector RAG with **0% stale-answer error rate**, plus transparent failure analysis.

---

## 7. Technical Interview Q&A Prep

1. **Q: Why separate `classify_conflict` from `apply_classification_decision`?**  
   *A:* Keeping `classify_conflict` pure and stateless (operating on immutable `ClaimSnapshot` / `MemorySnapshot` dataclasses) makes conflict policy 100% deterministic and unit-testable without DB mocks, while allowing `IngestionService` to apply multi-record updates atomically in one SQLAlchemy transaction.
2. **Q: How did you verify live Gemini schema reliability?**  
   *A:* `google-genai==1.66.0` rejected `Enum` fields with defaults via Pydantic `$ref`/`allOf` schema generation, so `_GeminiExtractedClaim` maps enum fields as `Literal[...]` before coercing to `EntityType`/`TemporalPrecision`/`CertaintyLevel`, with automatic fallback if quotas (`429`) or transient failures occur.
3. **Q: Why does Vector RAG still lag on the untouched benchmark even when given Gemini 2.5 Flash and metadata?**  
   *A:* Append-only top-k cosine similarity retrieves superseded (`Tornado`) or competing chunks (`33.33%` accuracy, `55.56%` stale error rate, `0%` unsupported rejection on the 9-case Gemini subset) because it has no structural lifecycle state (`HISTORICAL`, `PENDING_REVIEW`), context isolation, or temporal interval enforcement.
4. **Q: How does dependency propagation avoid infinite loops?**  
   *A:* `dependency_tracker.py` maintains a `visited` set and bounded `max_hops` depth limit during BFS traversal over `DEPENDS_ON` edges, verified explicitly by `test_supersede_propagates_needs_review_multihop_and_preserves_history_and_cycles`.
5. **Q: Where did MemoryMesh honestly fail on the fresh untouched benchmark?**  
   *A:* Most notably `f_ooo_2` (`"before November 20, 2026"` mapped strictly to `as_of=2026-11-19T23:59:59Z`, missing a legacy `2018-2020` `Bottle` interval and un-dated `Tornado` prior value), plus 4 fallback grammar/context/attribute-gating cases (`f_unsup_1`, `f_ctx_3`, `f_auth_2`, `f_inj_2`) preserved unaltered for honest reporting.

---

## 8. Known Limitations & Deployment Blockers

1. **Deterministic Fallback Grammar (`f_ctx_3`, `f_auth_2`, `f_inj_2`):** Fallback regex rules still miss complex phrasing like `"The Timberline reporting service uses DuckDB"` (`f_ctx_3`), and strict deterministic answers can differ on phrasing expectations (`f_auth_2`, `f_inj_2`). Live `gemini-2.5-flash` resolves open-domain extraction cleanly, though `expected_answer_excludes` substring scoring penalizes Gemini when it naturally echoes `"migrated from <old>"` from stored `evidence_text`.
2. **Free-Tier LLM Quota & Latency:** Live `gemini-2.5-flash` adds ~`2.0s` avg latency vs ~`27 ms` in deterministic fallback mode and is bounded by Free Tier `15 RPM` limits (`--pace-seconds 4.5` required for batch LLM runs).
3. **Public Multi-Tenant Write Isolation:** `POST /api/v1/arena/compare` isolates runs in per-request ephemeral SQLite DBs; setting `PUBLIC_DEMO_MODE=true`, `TRUST_UNAUTHENTICATED_SOURCE_TYPES=false`, `ALLOW_DESTRUCTIVE_DEMO_ROUTES=false`, and `ADMIN_API_KEY` (as configured in `.env.production.example`) blocks unauthenticated mutations on shared DB writes (`/memories/ingest`, `/conflicts/{id}/resolve`, `/demo/*`, `/evaluations/*/run`) and caps unauthenticated source trust, while preserving read-only exploration and Memory Arena demos.
4. **Public Hosting Scope:** Local Docker Compose (`backend` + `frontend` Nginx + SQLite persistence + public-demo security guards) is verified end-to-end on this host; no remote cloud URL has been provisioned or fabricated. See [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) and [docs/SUBMISSION_CHECKLIST.md](docs/SUBMISSION_CHECKLIST.md) for local startup and fallback procedures.

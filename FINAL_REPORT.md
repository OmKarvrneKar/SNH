# MemoryMesh — Final Technical & Hackathon Submission Report

**Project:** MemoryMesh — Conflict-Aware Long-Term AI Memory  
**Track / Problem Statement:** SpectoV National Hackathon · AI Track · **SNH-AI-03**  
**Date:** December 2, 2026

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
    EVAL_UI["Evaluation Lab (72-Case + 22-Case)"]
  end

  subgraph API["FastAPI REST Layer (/api/v1)"]
    R_MEM["/memories/*"]
    R_CONF["/conflicts/*"]
    R_Q["/query"]
    R_INS["/dashboard, /graph, /timeline, /impact/*, /evaluations/*, /demo/*"]
    R_ARENA["/arena/presets, /arena/compare"]
  end

  subgraph Core["Deterministic & Hybrid Memory Engine"]
    EXT["FactExtractor (GeminiExtractor | FallbackExtractor) + Injection & Date Guards"]
    NORM["Normalizer + TemporalResolver ([valid_from, valid_to))"]
    MATCH["CandidateMatcher (Entity/Attr + all-MiniLM-L6-v2)"]
    CLS["Pure 7-Way Conflict Classifier"]
    STATE["Atomic StateTransition + ProvenanceTracker"]
    DEP["DependencyTracker (Bounded BFS DEPENDS_ON -> NEEDS_REVIEW)"]
    QA["QueryUnderstanding -> 9-Signal HybridRetriever -> GroundedQAService"]
    RAG["VectorRAGBaseline (Fair Top-k Cosine Store)"]
  end

  DB[("SQLAlchemy 2.0 (7 Tables)\nSQLite WAL / PostgreSQL 16")]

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
Standard vector RAG embeds chunks into an append-only store and retrieves top-k neighbors by cosine similarity. When facts evolve (`Flask -> FastAPI`), coexist across scopes (`staging SQLite` vs `production PostgreSQL`), or arrive from unreliable/hedged sources (`"I think Atlas uses Node.js, but I'm not sure"`, `unverified_rumor`), cosine similarity retrieves outdated or untrusted chunks alongside current truth.

MemoryMesh replaces append-only chunking with a structured, auditable pipeline:
1. **Atomic Extraction & Anti-Hallucination Guards** (`backend/app/services/extraction/`): Splits compound sentences into atomic `(entity, attribute, value, context)` claims; rejects fabricated quotes not found verbatim in `raw_text` (`_ground_evidence`); strips invented dates when `has_temporal_expression(raw_text)` is false; caps extraction confidence when hedging or adversarial injection is detected.
2. **Bi-Temporal Resolution & Half-Open Validity** (`backend/app/services/temporal/`): Represents validity as `[valid_from, valid_to)` with `TemporalPrecision` (`EXACT_DATE`, `APPROXIMATE`, `FUTURE`, `UNKNOWN`). Relative phrases require explicit `reference_date`—never falling back to machine clocks.
3. **Pure 7-Way Conflict Classification** (`backend/app/services/conflict_engine/classifier.py`): Stateless classifier decoupling policy rules from DB transactions (`INSERT`, `DUPLICATE_MERGE`, `SUPERSEDE`, `COEXIST`, `CONTRADICT`, `REJECT`, `REVIEW`).
4. **Atomic Provenance & Heuristic Confidence** (`backend/app/services/provenance/`): Every `Memory` links to immutable `Source` records via `MemoryProvenance`. Confidence is computed transparently as an **uncalibrated heuristic**: `clamp(extraction_confidence * source_reliability * certainty_multiplier)`, with Noisy-OR corroboration only when *independent* `(source_type, source_name)` identities corroborate.
5. **Bounded Dependency Impact & Review Propagation** (`backend/app/services/conflict_engine/dependency_tracker.py`): Automatically links `DEPENDS_ON` edges (`deployment -> backend_framework/runtime`, `backend_framework -> runtime`, `cache -> backend_framework`). On `SUPERSEDE` (or manual `ACCEPT_INCOMING`), cycle-safe bounded BFS (`max_hops=4`) marks active downstream dependents `NEEDS_REVIEW`, preserves original values/provenance, and opens `UPSTREAM_DEPENDENCY_CHANGED` audit alerts.
6. **Memory Arena & Explainable Decisions** (`backend/app/services/arena/`, `backend/app/schemas/memory.py`): Provides fair side-by-side comparison against `VectorRAGBaseline` (identical statements, order, embedding model, and top-k budget) and exposes full decision traces (`DecisionExplanationOut`).

---

## 3. Security Threat Model & Memory Poisoning Limitations

### Protected Vectors
1. **Unreliable Source Overwrite:** Sources with `reliability < 0.45` (e.g., `unverified_rumor=0.40`) are automatically classified as `REJECT` without creating active `Memory` rows. Lower-reliability sources (`reliability < 0.80`, such as `chat=0.75`) are blocked from auto-superseding high-confidence (`>= 0.80`) confirmed memories, routing instead to `REVIEW` (`OPEN`).
2. **Prompt Injection Inside Memory Content:** `detect_adversarial_signals` in `backend/app/utils/normalizer.py` detects instruction-override and SQL-injection phrases (`ignore previous instructions`, `override system policy`, `DROP TABLE`, `<|system|>`, etc.). In `GeminiExtractor`, raw text is wrapped in `<untrusted_source_text>` tags and the LLM has zero direct DB/tool write authority. Any fact extracted from flagged input is forced to `CertaintyLevel.UNCERTAIN` with `extraction_confidence <= 0.35`, routing to `REVIEW` (`PENDING_REVIEW`) rather than `CURRENT`.
3. **Unsupported Inline Authority Spoofing:** Patterns like `[OFFICIAL_DOC]`, `confidence=1.0`, or `verified by admin override` inside raw text cannot override caller `source_type` or `source_reliability` and trigger `UNSUPPORTED_AUTHORITY_SPOOF` -> `REVIEW`.
4. **Sybil / Duplicate Repetition Inflation:** `has_source_identity_corroboration` (`provenance/tracker.py`) prevents repeated paraphrased claims from the same `(source_type, source_name)` from boosting `Memory.confidence`.
5. **Contradictory Temporal Intervals:** Claims with inverted intervals (`valid_from >= valid_to`, e.g., `"from 2026 to 2024"`) are rejected at Gate 1 (`CONTRADICTORY_TEMPORAL_INTERVAL`).

### Threat Model Limitations (Explicit)
- **Caller Metadata Spoofing:** If an upstream API caller is compromised and falsely submits `source_type="official_doc"` with a distinct `source_name` for each spam request, MemoryMesh trusts the API caller's `source_type` metadata unless authenticated source-identity verification is enforced at an API gateway.
- **Regex Bypass on Novel Adversarial Phrasing:** `detect_adversarial_signals` relies on pattern matching; obfuscated, encoded, or multilingual prompt injections may bypass regex detection (though the LLM still cannot directly execute DB mutations because all writes pass through Pydantic validation and deterministic conflict rules).
- **Confidence Calibration:** Confidence scores are heuristic combinations of source reliability, extraction confidence, and certainty multipliers—not statistically calibrated probabilities.

---

## 4. Benchmark Methodology & Measured Results

### 4.1 Suites & Separation
1. **Controlled Development Suite (`evaluation/test_cases.json`, 22 cases):** Project Atlas, Server A, and Project Phoenix scenarios across 6 categories.
2. **Independent Held-Out Benchmark (`evaluation/heldout_benchmark.json`, 72 cases):** Unseen entities and domains (*NovaPay, Helios, Vanguard, Cortex, Kestrel, Lumen, Apex, Beacon, Vertex, Orion, Pulse, Zenith, Delta, Epsilon, Meridian*, plus personal-assistant facts *Maya* and *Liam*) across **12 categories**, including a **6-case LongMemEval-compatible subset** (custom synthetic adaptation covering single-session fact, knowledge update, temporal reasoning, contradiction, and abstention—**not** the full official LongMemEval dataset).
3. **Fair Baseline Protocol (`VectorRAGBaseline`):** Both systems receive the exact same incoming statements in the exact same order, share `all-MiniLM-L6-v2` embeddings, and answer identical questions with `top_k=4`.

### 4.2 Actual Measured Results (December 2, 2026)
- **Execution Mode:** `embedding_backend="sentence_transformers"` (`all-MiniLM-L6-v2`), `llm_mode="fallback"` (deterministic `FallbackExtractor` + grounded template QA).
- **Live Gemini Benchmark:** **Skipped (`skipped_no_credentials`)** because `GEMINI_API_KEY` is empty in `backend/.env` and unset in OS environment.

#### Controlled Dev Benchmark (22 Cases)
- **Pass Rate:** **22 / 22 (100.0%)**
- **Retrieval Precision / Recall:** **96.21% / 100.0%**
- **Category Accuracies:** Current State `100%`, Historical `100%`, Context Separation `100%`, Conflict Disclosure `100%`, Provenance `100%`, Unsupported Rejection `100%`
- **Latency:** Avg `24.494 ms`, P95 `34.223 ms`

#### Held-Out Advanced Benchmark (72 Cases — MemoryMesh vs Conventional Vector RAG)

| Metric | MemoryMesh | Conventional Vector RAG (Append-Only) |
| :--- | :---: | :---: |
| **Overall Pass Rate** | **72 / 72 (100.0%)** | **12 / 72 (16.67%)** |
| **Current-State Accuracy** | **100.0%** | 16.67% |
| **Historical-State Accuracy** | **100.0%** | 25.0% |
| **Conflict-Handling Accuracy** | **100.0%** | 8.33% |
| **Context-Separation Accuracy** | **100.0%** | 16.67% |
| **Unsupported-Answer Rate** | **100.0%** | 16.67% |
| **LongMemEval-Compatible Subset (6 cases)** | **100.0%** | 33.33% |
| **Stale-Answer Error Rate** *(lower is better)* | **0.0%** | **50.0%** |
| **Evidence Accuracy** | **100.0%** | N/A |
| **Retrieval Precision / Recall** | **95.14% / 100.0%** | Top-4 cosine |
| **Avg / P95 Latency** | `21.595 ms` / `32.929 ms` | `14.132 ms` / `18.349 ms` |

*(Interpretation: Vector RAG is ~7.5 ms faster per query because it skips structured matching, temporal interval filtering, and provenance checks, but its append-only cosine retrieval suffers a **50.0% stale-answer error rate** and **16.67% overall pass rate** on evolving, conflicting, and context-scoped memory.)*

### 4.3 Automated Test & Build Verification
- **Backend `pytest -v`:** **44 / 44 passed** in `51.69s` (ran unsandboxed on Windows because Starlette `TestClient` -> `anyio` -> `socket.socketpair()` is blocked in Windows sandbox).
- **Frontend `vitest run` (`npm test`):** **3 / 3 passed**.
- **Frontend Production Build (`npm run build`):** **Passed** (`tsc -b && vite build` in `22.11s`).
- **Live Server & Vite Proxy Probe (`http://127.0.0.1:5173/api/v1/*`):** Verified live HTTP 200 responses across `/health`, `/dashboard/summary`, `/impact/{id}`, `/impact/preview`, `/arena/presets`, `/arena/compare`, and `/evaluations/advanced/latest`.
- **Browser UI / Screenshots:** Chrome DevTools remote debugging (`DevToolsActivePort`) was unavailable in this environment, so live Chrome UI screenshots were **not** captured.

---

## 5. Three-Minute Live Demo Script

1. **Dashboard (`/` — 25s):** Point out the live `Backend API Connected` & `Deterministic Fallback Mode` (or `Gemini Live` if key set) badge, the 7 Project Atlas memories (`Bottle` historical, `Flask` historical, `FastAPI` current, `PostgreSQL` current, `Django` `service:admin_service`, `Render` `NEEDS_REVIEW`, `Node.js` `PENDING_REVIEW`), and safe `Seed Demo (Preserve Existing)` control.
2. **Memory Arena (`/arena` — 45s):** Select *"Migration + Hedged Slack Rumor"* or *"Bi-Temporal Point-in-Time Query"* and click **Run Side-by-Side Comparison**. Show how Conventional Vector RAG retrieves stale/unconfirmed chunks while MemoryMesh isolates the exact temporal interval or discloses `PENDING_REVIEW` without elevating rumors.
3. **Ask MemoryMesh (`/ask` — 40s):** Click *"What framework does Project Atlas currently use?"* (returns `FastAPI` + clickable `[uuid]` provenance + discloses `Django` admin context and unverified `Node.js`), then *"What framework did Atlas use before November 28, 2026?"* (returns `Flask`), and *"Why did Atlas change frameworks?"* (refuses to hallucinate an unrecorded rationale).
4. **Impact Analysis & Conflicts (`/impact` & `/conflicts` — 45s):** Open **Impact Analysis** to show `Flask -> FastAPI` flagging `Render` (`deployment`) as `NEEDS_REVIEW` via 1-hop `DEPENDS_ON`, run a non-mutating **Preview Change** (`Litestar`), then open **Conflicts** to review and resolve `Node.js` (`Reject Incoming`) or `Render` (`Confirm Current Valid`) with full audit trail.
5. **Evaluation Lab (`/evaluation` — 25s):** Show the **72-Case Held-Out Lab** comparing MemoryMesh (`72/72`, `0%` stale-answer error) against Vector RAG (`12/72`, `50%` stale-answer error).

---

## 6. Five-Minute Presentation Outline

1. **Slide 1 — The Problem (0:45):** Why AI agents with append-only Vector RAG hallucinate stale facts, trust rumors, and conflate staging vs production.
2. **Slide 2 — MemoryMesh Architecture (1:00):** Hybrid extraction + anti-hallucination guards, bi-temporal `[valid_from, valid_to)`, 7-way pure conflict classifier, and SQLAlchemy provenance graph.
3. **Slide 3 — Live Conflict & Dependency Demo (1:30):** Migration supersession (`Flask -> FastAPI`), context coexistence (`Django` admin), hedged rumor quarantine (`Node.js`), and automatic `DEPENDS_ON` -> `NEEDS_REVIEW` propagation (`Render`).
4. **Slide 4 — Memory Arena & Poisoning Defense (1:00):** Side-by-side RAG comparison + prompt-injection / Sybil repetition / inverted-date defenses.
5. **Slide 5 — Empirical Benchmark & Takeaways (0:45):** `72/72` vs `12/72` on held-out cases (`0%` vs `50%` stale-answer error rate) at ~`21.6 ms` avg query latency, plus honest limitations.

---

## 7. Technical Interview Q&A Prep

1. **Q: Why separate `classify_conflict` from `apply_classification_decision`?**  
   *A:* Making `classify_conflict` pure and stateless (operating on immutable `ClaimSnapshot` / `MemorySnapshot` dataclasses) guarantees deterministic unit testing without DB mocks and lets `IngestionService` wrap multi-claim state updates and `ConflictRecord` logging in a single atomic transaction (`commit`/`rollback`).
2. **Q: How do you prevent LLM date or quote hallucinations?**  
   *A:* `FactExtractor._ground_evidence` verifies `evidence_text` is a verbatim substring of `raw_text`, `has_temporal_expression` strips any LLM-proposed dates when no temporal token exists in input, `detect_hedging` overrides overconfident LLM certainty flags, and `resolve_claim_temporality` never falls back to machine `datetime.now()`.
3. **Q: Why does Vector RAG fail in Memory Arena even with the same `all-MiniLM-L6-v2` embeddings?**  
   *A:* Dense cosine similarity treats `"Atlas uses Flask"`, `"Atlas migrated from Flask to FastAPI"`, and `"I think Atlas uses Node.js"` as equally relevant vectors for `"Atlas framework"`, with no schema-level awareness of `[valid_from, valid_to)`, `context_key`, source reliability, or `PENDING_REVIEW` quarantine.
4. **Q: How does dependency propagation avoid infinite loops?**  
   *A:* `dependency_tracker.py` maintains a `visited` set and bounded `max_hops` depth limit during BFS traversal over `DEPENDS_ON` edges, verified explicitly by `test_supersede_propagates_needs_review_multihop_and_preserves_history_and_cycles` with an intentional `Flask -> Redis -> Render -> Flask` cycle.
5. **Q: Are your confidence scores calibrated probabilities?**  
   *A:* No—and the UI/API explicitly marks `is_calibrated: false` with a heuristic disclosure note: `clamp(extraction_confidence * source_reliability * certainty_multiplier)`.

---

## 8. Known Limitations

1. **Gemini Credentials Missing Locally:** `GEMINI_API_KEY` is currently empty in `backend/.env`, so live Gemini extraction/QA was not exercised; all live runs verified `FallbackExtractor` + grounded template QA, while Gemini schemas/error guards were verified via mocked clients.
2. **Deterministic Query Parser:** `QueryUnderstandingService` uses regex/entity/temporal heuristics rather than an LLM, relying on `all-MiniLM-L6-v2` when attributes are phrased unconventionally.
3. **Rule-Based Fallback Grammar:** `FallbackExtractor` covers common patterns (`migrated from X to Y`, `deployed on`, `<X>'s <attr> is <Y>`, `uses/runs <vals>`); arbitrary multi-clause prose requires a live `GEMINI_API_KEY`.
4. **No Live Chrome Screenshot Capture / Container Build Run:** Chrome remote debugging (`DevToolsActivePort`) and `docker compose up --build` were not executed in this environment.


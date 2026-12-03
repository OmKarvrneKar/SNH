# MemoryMesh — Technical Review & Judge Q&A Reference

**SpectoV National Hackathon · AI Track · Problem Statement SNH-AI-03**

---

### Q1: How does MemoryMesh differ from adding metadata timestamps and reranking to a Vector RAG index?
Top-k cosine RAG operates on *unstructured text chunks*: even when given `reported_at` and `source_type`, superseded facts (`Flask`, `MariaDB`), hedged rumors (`Node.js`), and competing claims remain co-retrieved in the same top-k window (`42.86%` stale error rate in 28-case fallback untouched eval; `55.56%` in 9-case live Gemini subset). MemoryMesh resolves claims into canonical `(entity, attribute, context_key)` slots with explicit lifecycle states (`CURRENT`, `HISTORICAL`, `PENDING_REVIEW`, `DISPUTED`, `NEEDS_REVIEW`, `REJECTED`), half-open `[valid_from, valid_to)` validity, and deterministic policy rules—filtering out superseded/disputed claims before answer synthesis.

### Q2: Why keep the 7-way conflict classifier (`classifier.py`) pure and separate from SQLAlchemy mutations?
`classify_conflict` operates strictly on immutable `ClaimSnapshot` and `MemorySnapshot` dataclasses with zero DB or network side effects. That keeps conflict rules 100% deterministic, reproducible, and unit-testable (`RULE_IDENTIFIERS` logged in `rule_trace` for every decision), while `IngestionService.ingest` + `apply_classification_decision` wrap all inserts, supersessions, provenance inserts, and downstream `NEEDS_REVIEW` updates inside one atomic SQLAlchemy transaction (`commit`/`rollback` verified on failure).

### Q3: How do you prevent Gemini from inventing dates, citations, or rationales during extraction and QA?
- **Extraction (`FactExtractor`):** `_ground_evidence` drops quotes not verified verbatim in `raw_text`; `has_temporal_expression` clears fabricated dates when no temporal cue appears; `detect_hedging` overrides overconfident `CertaintyLevel` values; `<untrusted_source_text>` tags isolate untrusted prose (verified live when Gemini extracted `0` claims on an override injection); and Pydantic structured schema maps enums via `Literal[...]` for `google-genai==1.66.0` compatibility.
- **Grounded QA (`GroundedQAService`):** Strips ungrounded causal claims (`CAUSAL_REASON_RE` unless present in stored `evidence_text`), flips abstention phrasing to `AnswerStatus.NOT_FOUND`, runs attribute-aware evidence gating (`_filter_by_requested_attribute`), and reconciles citations (`_reconcile_citations_and_evidence`) so every `[uuid]` in the answer exists in `QueryResponse.evidence`.

### Q4: Why are confidence scores labeled "uncalibrated heuristic" rather than probabilities?
`compute_confidence` uses a deterministic clamped product (`extraction_confidence * source_reliability * certainty_multiplier`) with Noisy-OR corroboration only when distinct `(source_type, source_name)` identities agree (preventing same-source repetition inflation). Because we have not fitted probability calibration curves (e.g., Platt scaling / isotonic regression) against a labeled calibration validation split, the UI and schemas explicitly expose `is_calibrated: false` and label scores as heuristic.

### Q5: How does dependency impact propagation work, and how are cycles avoided?
`DependencyTracker.infer_dependencies` automatically wires typed `DEPENDS_ON` edges across normalized architectural attributes (e.g., `deployment -> backend_framework`, `backend_framework -> runtime_language`, `cache -> backend_framework`) strictly within compatible context scopes (`scope:default` does not falsely link to `service:admin_service`). On `SUPERSEDE` (or manual `ACCEPT_INCOMING`), `propagate_supersession_dependencies` traverses `DEPENDS_ON` edges via breadth-first search bounded by `visited` and `max_hops` (`default=4`), marking active downstream records `NEEDS_REVIEW` without corrupting their values/provenance. Hypothetical `/api/v1/impact/preview` computes the exact impact set in read-only memory (`Litestar` preview verified non-mutating).

### Q6: How fair was the Vector RAG comparison? Could RAG have been handicapped?
In [COMPETITION_VALIDATION.md](../COMPETITION_VALIDATION.md), we audited our own earlier `72/72 vs 12/72` run and fixed three fairness gaps:
1. Passed explicit `source_type` alongside `source_name` and `reported_at` into `VectorRAGBaseline` and updated `RAG_SYSTEM_PROMPT` so RAG can reason over authority and dates.
2. Added similarity-threshold abstention (`< 0.20`) to deterministic extractive RAG so unrelated questions can reject cleanly.
3. Stripped MemoryMesh-internal enum tokens (`PENDING_REVIEW`, `DISPUTED`, `NEEDS_REVIEW`, etc.) from RAG's factual correctness rubric and evaluated both systems using the same `all-MiniLM-L6-v2` embedder and `gemini-2.5-flash` LLM.
Even with full metadata and Gemini, Vector RAG scored `3/9 (33.33%)` (`55.56%` stale error) vs MemoryMesh `8/9 (88.89%)` (`0.0%` stale error) on the frozen untouched subset.

### Q7: What honestly failed, and what are the system's remaining limitations?
1. **Frozen Untouched Original Failures (Preserved Verbatim):** On the `28`-case untouched fallback run, MemoryMesh scored `23/28 (82.14%)` with 5 failures: `f_ooo_2` (before-date query missing explicit `previous_value`), `f_unsup_1` (attribute-gating missing `message_broker`), `f_ctx_3` (fallback regex missed `"reporting service"`), `f_auth_2` (`FakeLang` spoof quarantine phrasing mismatch), and `f_inj_2` (`PoisonDB` quarantined as `PENDING_REVIEW`, failing `expected_fact_contains=["PostgreSQL"]`). Post-fix regression fixed `f_ooo_2` and `f_unsup_1` (`25/28 = 89.29%`).
2. **Naive Substring Exclusion on Phrased Gemini Answers:** In post-fix live Gemini evaluation (`5/9` automated strict pass vs `9/9` semantic accuracy under human inspection), Gemini cited the current/historical answer accurately but quoted migration origins like `"having migrated from Tornado"` verbatim from stored `evidence_text`, triggering `expected_answer_excludes` penalties.
3. **Single-Tenant Shared DB Writes & Rate Limits:** For public internet hosting, set `PUBLIC_DEMO_MODE=true` and `TRUST_UNAUTHENTICATED_SOURCE_TYPES=false` (included in `.env.production.example`) to lock shared writes without `X-Admin-Key`, cap unauthenticated source trust, and keep isolated `/arena/compare` demos + read-only browsing open safely.


# MemoryMesh — Conflict-Aware Long-Term AI Memory

Built for **SpectoV National Hackathon (SNH-AI-03)**.

## Current Status: Milestone 2 (Memory Intelligence)
- **Milestone 1 (Complete):** Repository scaffold, Pydantic settings, 7-table SQLAlchemy 2.0 schema with composite indexes, and FastAPI `/api/v1/health`.
- **Milestone 2 (Complete):** Fact extraction (`GeminiExtractor` + `FallbackExtractor`), anti-hallucination validation, canonical normalization, bi-temporal resolution, existing-memory matching (deterministic + `all-MiniLM-L6-v2` embeddings), pure 7-way conflict classifier (`INSERT`, `DUPLICATE_MERGE`, `SUPERSEDE`, `COEXIST`, `CONTRADICT`, `REJECT`, `REVIEW`), atomic transaction persistence, provenance tracking, and ingestion/inspection API routes.

---

## Ingestion Flow (Milestone 2)

```text
POST /api/v1/memories/ingest
  │
  ├─► 1. Idempotency Check (same source_type + source_name + raw_text + reported_at, or idempotency_key)
  ├─► 2. Fact Extraction (Gemini structured JSON or deterministic FallbackExtractor)
  ├─► 3. Anti-Hallucination & Normalization
  │        • Rejects invented dates when raw text has no temporal expression
  │        • Anchors relative dates ONLY when reference_date is supplied (never falls back to machine clock)
  │        • Canonicalizes entities, attributes, values, context keys, and lexical hedging phrases
  ├─► 4. Deterministic Confidence Scoring
  │        • effective_confidence = clamp(extraction_confidence * source_reliability * certainty_multiplier)
  ├─► 5. Existing-Memory Matching (Deterministic entity+attribute+context first + MiniLM cosine support)
  ├─► 6. Pure 7-Way Conflict Classifier (stateless, threshold-configurable)
  │        • INSERT | DUPLICATE_MERGE | SUPERSEDE | COEXIST | CONTRADICT | REJECT | REVIEW
  └─► 7. Atomic State Transitions & Audit Log
           • Preserves superseded facts as HISTORICAL with valid_to
           • Adds MemoryProvenance rows & MemoryRelationship edges (SUPERSEDES, COEXISTS_WITH, CONFLICTS_WITH)
           • Records ConflictRecord explanation & rule trace (rolls back entire batch on error)
```

---

## API Endpoints Available Now

- `GET /api/v1/health` — Database and runtime provider readiness
- `POST /api/v1/memories/ingest` — Ingest natural-language text with source metadata & optional `reference_date`
- `GET /api/v1/memories` — List/filter memories (`entity`, `attribute`, `context_key`, `status`)
- `GET /api/v1/memories/{memory_id}` — Inspect a single memory with full provenance chain
- `GET /api/v1/conflicts` — Inspect conflict/resolution audit records (`resolution`, `resolution_state`)

---

## Quickstart & Testing

```powershell
cd e:\SNH\backend
copy .env.example .env
uvicorn app.main:app --reload
```

Run the automated test suite:
```powershell
cd e:\SNH\backend
pytest -v
```

---

## Known Limitations (Scope Deferred to Upcoming Milestones)

1. **Retrieval & Grounded QA (`/api/v1/query`):** Not implemented yet (planned for Milestone 3).
2. **Manual Conflict Resolution & Dependency Propagation (`NEEDS_REVIEW`):** `OPEN` `ConflictRecord` items are persisted and inspectable, but `POST /conflicts/{id}/resolve` and downstream `DEPENDS_ON` review propagation are deferred to Milestone 3/4.
3. **Fallback Extractor Grammar Coverage:** Without `GEMINI_API_KEY` (`LLM_PROVIDER=fallback`), extraction relies on deterministic patterns optimized for SVO claims, compound `with`/`and` clauses, explicit migrations, service/env contexts, and hedging detection; richer multi-paragraph prose requires `GeminiProvider`.
4. **Frontend, Graph/Timeline UI & Evaluation Harness:** Deferred to later milestones as scoped.

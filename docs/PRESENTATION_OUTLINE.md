# MemoryMesh — 5-Minute Presentation Outline

**SpectoV National Hackathon · AI Track · Problem Statement SNH-AI-03**

---

## Slide 1 — Basic information (0:20)

- **Title** — MemoryMesh, conflict-aware long-term AI memory.
- **Track** — AI. **Problem statement** — `SNH-AI-03`.
- Fill in your full name and the organizer-assigned project ID before exporting.

## Slide 2 — Problem and context (0:35)

- An engineering assistant needs to distinguish the current framework, the framework used before a migration, and the framework used by a different service.
- Ask what happens when a newer document disagrees with the official record. A wrong answer can misdirect a deployment or an incident response.

## Slide 3 — Solution architecture (0:50)
- **Pipeline:**
  1. **Hybrid Atomic Extraction (`Gemini 2.5 Flash` + `FallbackExtractor`):** Splits compound prose into atomic claims with anti-hallucination verbatim grounding (`_ground_evidence`) and `<untrusted_source_text>` prompt-injection guards.
  2. **Bi-Temporal Validity:** Half-open `[valid_from, valid_to)` intervals without clock-guessing when dates are missing (`EXACT_DATE`, `APPROXIMATE`, `FUTURE`, `UNKNOWN`).
  3. **Pure 7-Way Conflict Classifier:** `INSERT`, `DUPLICATE_MERGE`, `SUPERSEDE`, `COEXIST`, `CONTRADICT`, `REJECT`, `REVIEW` decoupled cleanly from atomic SQLAlchemy transactions.
  4. **Immutable Provenance + Bounded `DEPENDS_ON` Graph:** Tracks `Source` -> `Memory` lineage and flags downstream dependents (`NEEDS_REVIEW`) via cycle-safe bounded BFS (`max_hops=4`).

## Slide 4 — AI Track details (0:55)

- **Models and data** — Gemini 2.5 Flash via Google GenAI for optional structured extraction and answer formulation. `all-MiniLM-L6-v2` produces 384-dimensional vectors stored with memory records in SQLite. The live judge demo uses deterministic extraction and hash vectors. No custom training or fine-tuning was performed. The evaluation datasets are synthetic and include development, regression, and original untouched suites.
- **Retrieval and answers** — Resolve entity, attribute, and time, rank eligible memories, and return provenance-backed answers with citations. Deterministic state transitions own updates to stored facts.
- **Measured judge run** — Intel Core i5-10300H, 8 logical CPUs, 1.92 GiB available to Docker, and no GPU used by the fallback demo. A local smoke run measured 209 ms for the first current-framework request, 17 ms for the historical question, and 22 ms for the billing conflict. These are single HTTP round trips through Nginx. Fallback made zero Gemini calls for these examples. Live Gemini token counts were unavailable in this run.

## Slide 5 — Impact and demo (1:35)

- Open the isolated judge demo at `http://127.0.0.1:3001`.
- **Migration & History:** `Bottle (2024–2025)` -> `Flask` (`HISTORICAL` closing `2026-11-28`) -> `FastAPI` (`CURRENT`).
- **Context Isolation:** `service:atlas_admin_service` cleanly holds `Django` (`COEXIST`) without overwriting `FastAPI`.
- **Unverified Noise Quarantine:** Hedged Slack note (`Node.js` under `backend_technology`) routed to `PENDING_REVIEW`.
- **Genuine Contradiction:** Incompatible `Sanic` (`ADR`) vs `Tornado` (`official_doc`) on `service:atlas_billing_service` surfaced as `CONTRADICT` (`OPEN`, `DISPUTED`) for human resolution.
- **Grounded Citations + Non-Mutating Preview:** Ask answers cite verified `[uuid]` evidence pills, reject unbacked attributes (`Kubernetes version` -> `NOT_FOUND`), and `/impact/preview` simulates `FastAPI -> Litestar` without mutating DB state.

## Slide 6 — Benchmark results and limitations (0:40)

- Memory Arena uses the same statements, ordering, source metadata, embeddings, and top-k budget for both systems. Offline answer generation differs between the systems. The saved Gemini subset uses the same model for answer generation.
- **Poisoning & Public Safety Defenses:** Rejects low-reliability overwrites (`< 0.45`), quarantines prompt injections (`CONFIRMED` -> blocked, `PENDING_REVIEW`), blocks same-source repetition inflation, and supports `PUBLIC_DEMO_MODE`, `TRUST_UNAUTHENTICATED_SOURCE_TYPES`, `ADMIN_API_KEY`, and sliding-window rate limiting.

- **Untouched 28-Case Benchmark (Fallback):** **82.14% (23/28)** vs RAG **35.71% (10/28)** · **0.0% stale error** vs **42.86%** · **100.0% historical** vs **0.0%**.
- **Untouched 9-Case Gemini Subset (`gemini-2.5-flash`):** **88.89% (8/9)** vs RAG **33.33% (3/9)** · **0.0% stale error** vs **55.56%**. *(Plus honest post-fix automated vs manual review disclosure and preserved original failure trace `f_ooo_2`.)*
- The comparison uses small synthetic datasets. Confidence scores are heuristics. The evaluation JSON and reproducible demo commands ship with the repository.


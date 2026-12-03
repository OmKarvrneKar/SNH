# MemoryMesh — 5-Minute Presentation Outline

**SpectoV National Hackathon · AI Track · Problem Statement SNH-AI-03**

---

## Slide 1 — Problem: Why Append-Only Vector RAG Fails Long-Term Memory (0:45)
- **Hook:** Production agents don't lose accuracy because they forget text—they lose accuracy because vector databases cannot distinguish **superseded facts**, **competing contradictions**, **hedged rumors**, or **service-specific scopes**.
- **Measured Evidence:** Even when given timestamps, `source_type` metadata, and `gemini-2.5-flash`, fair top-k Vector RAG suffered **42.86%–55.56% stale-answer error rates** and **0% historical accuracy** on our untouched 28-case benchmark.

## Slide 2 — Architecture: Deterministic Bi-Temporal Lifecycle + Hybrid Extraction (1:00)
- **Pipeline:**
  1. **Hybrid Atomic Extraction (`Gemini 2.5 Flash` + `FallbackExtractor`):** Splits compound prose into atomic claims with anti-hallucination verbatim grounding (`_ground_evidence`) and `<untrusted_source_text>` prompt-injection guards.
  2. **Bi-Temporal Validity:** Half-open `[valid_from, valid_to)` intervals without clock-guessing when dates are missing (`EXACT_DATE`, `APPROXIMATE`, `FUTURE`, `UNKNOWN`).
  3. **Pure 7-Way Conflict Classifier:** `INSERT`, `DUPLICATE_MERGE`, `SUPERSEDE`, `COEXIST`, `CONTRADICT`, `REJECT`, `REVIEW` decoupled cleanly from atomic SQLAlchemy transactions.
  4. **Immutable Provenance + Bounded `DEPENDS_ON` Graph:** Tracks `Source` -> `Memory` lineage and flags downstream dependents (`NEEDS_REVIEW`) via cycle-safe bounded BFS (`max_hops=4`).

## Slide 3 — Live Product Walkthrough: 9-Memory Atlas Evolution (1:30)
- **Migration & History:** `Bottle (2018–2020)` -> `Flask` (`HISTORICAL` closing `2026-11-28`) -> `FastAPI` (`CURRENT`).
- **Context Isolation:** `service:atlas_admin_service` cleanly holds `Django` (`COEXIST`) without overwriting `FastAPI`.
- **Unverified Noise Quarantine:** Hedged Slack note (`Node.js` under `backend_technology`) routed to `PENDING_REVIEW`.
- **Genuine Contradiction:** Incompatible `Sanic` (`ADR`) vs `Tornado` (`official_doc`) on `service:atlas_billing_service` surfaced as `CONTRADICT` (`OPEN`, `DISPUTED`) for human resolution.
- **Grounded Citations + Non-Mutating Preview:** Ask answers cite verified `[uuid]` evidence pills, reject unbacked attributes (`Kubernetes version` -> `NOT_FOUND`), and `/impact/preview` simulates `FastAPI -> Litestar` without mutating DB state.

## Slide 4 — Fair Memory Arena & Security Defenses (1:00)
- **Apple-to-Apples Arena:** `VectorRAGBaseline` and `MemoryMesh` consume identical streams, `all-MiniLM-L6-v2` embeddings, `source_type` + dates, top-k budget, and `gemini-2.5-flash`.
- **Poisoning & Public Safety Defenses:** Rejects low-reliability overwrites (`< 0.45`), quarantines prompt injections (`CONFIRMED` -> blocked, `PENDING_REVIEW`), blocks same-source repetition inflation, and supports `PUBLIC_DEMO_MODE`, `TRUST_UNAUTHENTICATED_SOURCE_TYPES`, `ADMIN_API_KEY`, and sliding-window rate limiting.

## Slide 5 — Benchmark Rigor, Limitations & Submission Summary (0:45)
- **Untouched 28-Case Benchmark (Fallback):** **82.14% (23/28)** vs RAG **35.71% (10/28)** · **0.0% stale error** vs **42.86%** · **100.0% historical** vs **0.0%**.
- **Untouched 9-Case Gemini Subset (`gemini-2.5-flash`):** **88.89% (8/9)** vs RAG **33.33% (3/9)** · **0.0% stale error** vs **55.56%**. *(Plus honest post-fix automated vs manual review disclosure and preserved original failure trace `f_ooo_2`.)*
- **Zero-Setup Reproducibility:** Default SQLite persistence locally and in `docker-compose.yml`, **48/48** backend tests, **3/3** frontend tests, `0`-error Playwright verification.


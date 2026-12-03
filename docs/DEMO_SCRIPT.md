# MemoryMesh — Live Judge Demo Script

**Track / Problem Statement:** SpectoV National Hackathon · AI Track · **SNH-AI-03** (*Conflict-Aware Long-Term AI Memory*)  
**Dataset State Before Start:** Synthetic Project Atlas Demo Dataset (`7` events -> `9` memories, `3` open conflicts, `1` disputed claim)

---

## A. Pre-Demo Checklist (30 Seconds Before Judging)

1. Confirm both local servers are running (`http://127.0.0.1:8000/api/v1/health` and `http://127.0.0.1:5173`).
2. Check sidebar footer badge: `Backend API Connected` (`llm:gemini` or `llm:fallback`, `db:ok`).
3. If the database is empty or altered from prior tests, click **Load Project Atlas Demo** on Dashboard (`/`). Confirm counters read: `9` Total Memories, `4` Active Current, `2` Historical, `3` Open Conflicts, `1` Disputed.

---

## B. Primary 3-Minute Live Demo Sequence

### Step 1 — Dashboard Overview (`/` · 20s)
- Point out the value proposition (*"Tracks what changed, what conflicts, when information was valid, and why MemoryMesh believes something"*), live KPI counters (`9` memories / `3` open conflicts), recent conflict trace (`Sanic -> Tornado` contradiction + `Render` review alert), and benchmark comparison summary.

### Step 2 — Memory Arena: Vector RAG vs MemoryMesh (`/arena` · 35s)
- Select **"Migration + Hedged Slack Rumor"** preset and click **Compare Side-by-Side**.
- Highlight:
  1. Both systems receive the exact same statements, order, `all-MiniLM-L6-v2` embeddings, `source_type` + `reported_at` metadata, equal `top_k` budget, and shared `gemini-2.5-flash` LLM.
  2. MemoryMesh returns **FastAPI** cleanly, quarantines the hedged rumor (**Node.js** -> `PENDING_REVIEW`), and separates **Ingest**, **Retrieval + QA**, and **End-to-End Total** timings.

### Step 3 — Grounded QA, Citations, Historical Retrieval & Unsupported Rejection (`/ask` · 45s)
Run these 4 prompts in sequence:
1. **"What framework does Project Atlas currently use?"**
   - Observe `SUPPORTED` answer citing clickable inline `[uuid]` pills (`FastAPI`, `Sanic`, `Tornado`, `Django`) matching `OBSERVED EVIDENCE (4)` plus explicit disclosure of the unresolved `Tornado` dispute. Click a pill to open the Provenance Drawer.
2. **"Does the Atlas billing service use Tornado?"**
   - Observe `CONFLICTING` status surfacing both `Sanic` (`CURRENT` / `architecture_decision`) and `Tornado` (`DISPUTED` / `official_doc`) on `service:atlas_billing_service`.
3. **"What framework did Atlas use before November 28, 2026?"**
   - Observe historical `SUPPORTED` answer retrieving `Flask` (ended `2026-11-28`) alongside earlier `Bottle` (`2018-2020`).
4. **"What Kubernetes version does Project Atlas use?"**
   - Observe strict `NOT_FOUND` abstention (`0` evidence) proving attribute-aware gating rejects unrelated facts (`deployment=Render`) instead of hallucinating.

### Step 4 — Genuine Framework Contradiction & Manual Resolution (`/conflicts` · 30s)
- Select **`Project Atlas · backend_framework -> Tornado`** (`CONTRADICT`, `OPEN`).
- Show side-by-side comparison (`Sanic` vs `Tornado`) on the **same entity, same attribute (`backend_framework`), same context (`service:atlas_billing_service`), and overlapping time**.
- Optional live action: resolve with **Reject Incoming** / explanation (`"ADR-01 confirmed Sanic remains active in billing"`), showing the conflict moves cleanly into `HUMAN_REJECTED` audit history. *(Click **Load Project Atlas Demo** after judging if you want to restore the 9-memory default.)*

### Step 5 — Layered Memory Graph & Non-Mutating Dependency Impact Preview (`/graph` -> `/impact` · 35s)
- Open **`/graph`** briefly to show the left-to-right layered DAG: `Project Atlas` -> `HISTORICAL` (`Bottle`, `Flask`) -> `CURRENT` (`FastAPI`, `PostgreSQL`) -> `service:*` / `NEEDS_REVIEW` / `DISPUTED` -> immutable `Sources`.
- Open **`/impact`** (`Project Atlas · backend_framework=FastAPI (CURRENT)`):
  - Show `deployment = Render` flagged `NEEDS_REVIEW` via 1-hop `DEPENDS_ON` after the earlier `Flask -> FastAPI` migration.
  - Type **`Litestar`** into **Non-Mutating Impact Preview** and click **Preview Change**: highlight `"Hypothetical preview (non-mutating): changing backend_framework from 'FastAPI' to 'Litestar' would place 'Render' into NEEDS_REVIEW..."` and verify DB state remains unchanged (`Exit Preview`).

### Step 6 — Honest Benchmark Lab (`/evaluation` · 15s)
- Switch between **Untouched Fresh (28)** (`82.1%` vs `35.7%` Vector RAG, `0%` vs `42.9%` stale error), **Untouched Gemini (9)** (`88.9%` vs `33.3%`, `0%` vs `55.6%` stale error), and **Regression Lab (72)** (`72/72` vs `17/72`), pointing out separate post-fix regression disclosures and `0` untouched edits.

---

## C. Short 60-Second Ultra-Fast Pitch Demo

1. **Ask `/ask`:** *"What framework does Project Atlas currently use?"* -> FastAPI `[uuid]` + `Sanic`/`Tornado` disclosure, then *"What Kubernetes version does Project Atlas use?"* -> `NOT_FOUND`.
2. **Conflict Center `/conflicts`:** Click `Sanic` vs `Tornado` (`CONTRADICT`, `OPEN`).
3. **Impact Analysis `/impact`:** Type `Litestar` -> **Preview Change** (`Non-Mutating`) showing 1-hop `Render` impact.
4. **Arena `/arena`:** Run preset -> show `0%` stale leaks vs Vector RAG.

---

## D. Backup Sequence (Offline / API Failure / Gemini Quota 429)

MemoryMesh requires zero external network calls to demonstrate full lifecycle functionality:
1. Set `LLM_PROVIDER=fallback` in `backend/.env` (or let automatic fallback trigger transparently on `429`/network timeout) and restart Uvicorn (`python -m uvicorn app.main:app --port 8000`).
2. Confirm sidebar badge switches cleanly to `Deterministic Fallback Mode` (`~20–30 ms` local latency, no API quota needed).
3. Run the identical Steps 1–6 above: extraction (`FallbackExtractor`), 7-way classification, `DEPENDS_ON` -> `NEEDS_REVIEW` propagation, non-mutating `Litestar` preview, `Sanic` vs `Tornado` contradiction, `[uuid]` grounded answers, `NOT_FOUND` abstention, and Memory Arena side-by-side comparison all operate deterministically offline with `all-MiniLM-L6-v2` local weights.


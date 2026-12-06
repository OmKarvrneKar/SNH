# MemoryMesh — Live Judge Demo Script

**Track / Problem Statement:** SpectoV National Hackathon · AI Track · **SNH-AI-03** (*Conflict-Aware Long-Term AI Memory*)  
**Dataset State Before Start:** Synthetic Project Atlas Demo Dataset (`7` events -> `9` memories, `3` open conflicts, `1` disputed claim)

---

## A. Pre-Demo Checklist (30 Seconds Before Judging)

1. From the repository root, run `docker compose -f compose.judge.yml up --build -d`. Open `http://127.0.0.1:3001`.
2. Check the **Isolated Project Atlas demo** badge and health at `http://127.0.0.1:3001/api/v1/health`. Expect `fallback`, `hash`, and `database: ok`.
3. Confirm 9 total memories, 4 active, 2 historical, 3 open conflicts, and 1 disputed claim. Restart just the demo backend with `docker compose -f compose.judge.yml restart backend` before each recording.

---

## B. Primary 3-Minute Live Demo Sequence

### Step 1 — Dashboard Overview (`/` · 20s)
- Point out the value proposition (*"Tracks what changed, what conflicts, when information was valid, and why MemoryMesh believes something"*), live KPI counters (`9` memories / `3` open conflicts), recent conflict trace (`Sanic -> Tornado` contradiction + `Render` review alert), and benchmark comparison summary.

### Step 2 — Memory Arena: Vector RAG vs MemoryMesh (`/arena` · 35s)
- Select **"Migration + Hedged Slack Rumor"** preset and click **Compare Side-by-Side**.
- Highlight:
  1. Both systems receive the same statements, order, source metadata, hash embeddings, and retrieval budget. Fallback mode uses different deterministic answer-generation mechanisms for the two systems.
  2. MemoryMesh cites the evidence and identifies the Node.js claim as uncertain. Show **Ingest**, **Retrieval + QA**, and **End-to-End Total** timings from this run.

### Step 3 — Grounded QA, Citations, Historical Retrieval & Unsupported Rejection (`/ask` · 45s)
Run these 4 prompts in sequence:
1. **"What framework does Project Atlas currently use?"**
   - Observe `SUPPORTED` with FastAPI and context-specific evidence. Click the FastAPI citation to open its provenance.
2. **"Does the Atlas billing service use Tornado?"**
   - Observe `CONFLICTING` status surfacing both `Sanic` (`CURRENT` / `architecture_decision`) and `Tornado` (`DISPUTED` / `official_doc`) on `service:atlas_billing_service`.
3. **"What framework did Atlas use before November 28, 2026?"**
   - Observe the historical answer retrieving `Flask` before the November 28 migration. Ask what Atlas used in 2024 to inspect the earlier `Bottle` memory.
4. **"What Kubernetes version does Project Atlas use?"**
   - Observe strict `NOT_FOUND` abstention (`0` evidence) proving attribute-aware gating rejects unrelated facts (`deployment=Render`) instead of hallucinating.

### Step 4 — Genuine Framework Contradiction & Manual Resolution (`/conflicts` · 30s)
- Select **`Project Atlas · backend_framework -> Tornado`** (`CONTRADICT`, `OPEN`).
- Show side-by-side comparison (`Sanic` vs `Tornado`) on the **same entity, same attribute (`backend_framework`), same context (`service:atlas_billing_service`), and overlapping time**.
- Optional live action: resolve with **Reject Incoming** and explain the decision. The conflict moves to `HUMAN_REJECTED` in the audit history. Restart the demo backend to restore the original fixture for the next recording.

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
4. **Arena `/arena`:** Run the preset and compare the actual outputs. Use Evaluation Lab to show the saved aggregate stale-answer rate.

---

## D. Backup Sequence (Offline / API Failure / Gemini Quota 429)

After the images build, the judge demo runs offline with its default hash embedder. The live demo and saved MiniLM benchmark remain separately labeled. Without Docker, run `python -m app.judge_demo` from `backend` using the installed project environment, then start Vite from `frontend` with `VITE_PROXY_TARGET=http://127.0.0.1:8001` set in that terminal.

## Optional closing — Knowledge Replay

On the judge dashboard, open **Knowledge Replay**. Click **Atlas before late update**, then **Atlas after late update**. The fact date stays November 29. The first snapshot shows Flask from the architecture decision. The second shows FastAPI from a migration reported on November 30 and effective November 28. The replay timestamps in this fixture are simulated. Ordinary Ask MemoryMesh queries still use the current knowledge graph.


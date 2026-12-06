# MemoryMesh — Conflict-Aware Long-Term AI Memory

**SpectoV National Hackathon · AI Track · Problem Statement `SNH-AI-03`**

> *"MemoryMesh doesn't simply remember what you said. It tracks what changed, what conflicts, when information was valid, and why it believes something."*

Conventional vector-based RAG stores statements in append-only indexes. When facts evolve across time, sources contradict one another, rumors circulate with hedged language, or deployment scopes differ (`production` vs `staging` vs `billing_service`), top-k cosine similarity leaks stale, disputed, or out-of-scope chunks into LLM context. **MemoryMesh** replaces append-only chunk retrieval with a deterministic bi-temporal memory lifecycle, immutable provenance graph, dependency impact propagation, and verifiable grounded QA.

---

## Application Screenshots

### Dashboard & Live Knowledge Evolution
![MemoryMesh Dashboard](docs/screenshots/dashboard.png)

### Memory Arena — Side-by-Side Fair Comparison (`Vector RAG` vs `MemoryMesh`)
![Memory Arena Comparison](docs/screenshots/memory-arena.png)

### Grounded QA with Clickable Provenance Citations & Conflict Disclosure
![Ask MemoryMesh Citations](docs/screenshots/ask-citations.png)

### Genuine Contradiction Resolution (`Sanic` vs `Tornado` on `atlas_billing_service`)
![Conflict Resolution Center](docs/screenshots/conflict-center.png)

### Layered Memory Graph & Non-Mutating Dependency Impact Preview
| Layered Memory & Provenance Graph | Non-Mutating `FastAPI -> Litestar` Impact Preview |
| :---: | :---: |
| ![Memory Graph](docs/screenshots/memory-graph.png) | ![Impact Preview](docs/screenshots/impact-preview.png) |

### Evaluation Lab — Preserved Untouched & Regression Suites
![Evaluation Lab](docs/screenshots/evaluation-lab.png)

---

## Core Competitive Differentiators

1. **Pure 7-Way Conflict Classifier (`backend/app/services/conflict_engine/classifier.py`):** Decouples conflict policy (`INSERT`, `DUPLICATE_MERGE`, `SUPERSEDE`, `COEXIST`, `CONTRADICT`, `REJECT`, `REVIEW`) from atomic SQLAlchemy state transitions (`state_transition.py`), outputting exact rule identifiers (`rule_trace`) and plain-English reasoning for every decision.
2. **Bi-Temporal Validity Without Clock Guessing (`backend/app/services/temporal/`):** Tracks half-open `[valid_from, valid_to)` intervals (`EXACT_DATE`, `APPROXIMATE`, `FUTURE`, `UNKNOWN`), handles out-of-order ingestion and `BEFORE <date>` vs `AS_OF` queries, and never fabricates missing start/end dates.
3. **Anti-Hallucination & Memory Poisoning Guards (`backend/app/services/extraction/`, `backend/app/utils/normalizer.py`):**
   - Verbatim evidence grounding (`_ground_evidence`) drops unverified LLM quotes.
   - Ungrounded date guard (`has_temporal_expression`) strips hallucinated dates.
   - Adversarial detection quarantines prompt injections (`<untrusted_source_text>`) and inline authority spoofing (`[OFFICIAL_DOC] confidence=1.0`) into `PENDING_REVIEW`.
   - Same-source Sybil/duplicate repetition does not inflate heuristic confidence (`provenance/tracker.py`).
4. **Automatic `DEPENDS_ON` Linking & Non-Mutating Impact Preview (`dependency_tracker.py`):** Connects architectural dependencies strictly within compatible contexts, flags downstream records `NEEDS_REVIEW` via bounded cycle-safe BFS (`max_hops=4`) when upstream choices change, and supports dry-run `/api/v1/impact/preview`.
5. **Citation-Verified Grounded QA & Attribute Gating (`qa_synthesizer.py`):** Filters out unrelated evidence when a requested attribute is absent (`NOT_FOUND`) and guarantees every inline `[uuid]` citation exists in `QueryResponse.evidence`.
6. **Fair Memory Arena (`backend/app/services/arena/`):** Compares append-only `VectorRAGBaseline` against MemoryMesh on identical event streams, ordering, `all-MiniLM-L6-v2` embeddings, `source_type` + `reported_at` metadata, equal `top_k` budget, and shared `gemini-2.5-flash` generation.
7. **Zero-Setup Persistence & Public-Demo Hardening (`security.py`):** Runs cleanly out-of-the-box with WAL-mode SQLite locally and in Docker Compose, alongside `PUBLIC_DEMO_MODE`, `TRUST_UNAUTHENTICATED_SOURCE_TYPES`, `ALLOW_DESTRUCTIVE_DEMO_ROUTES`, `ADMIN_API_KEY`, and per-client sliding-window rate limits.

---

## Architecture Diagram

```mermaid
flowchart TB
  UI["React 18 + TypeScript + Tailwind Console\n(10 Routes · @xyflow/react · Recharts)"] -->|"/api/v1 HTTP/JSON"| API["FastAPI Router + Public Security Guards\n(Admin Key · Public Demo Mode · Rate Limiter)"]

  subgraph Pipeline["Extraction, Conflict Engine & Provenance"]
    EXT["FactExtractor\n(Gemini 2.5 Flash | FallbackExtractor)\n+ Injection, Hedging & Date Guards"]
    NORM["Normalizer + TemporalResolver\n([valid_from, valid_to))"]
    MATCH["CandidateMatcher\n(Canonical Keys + all-MiniLM-L6-v2)"]
    CLS["Pure 7-Way Classifier\n(INSERT · SUPERSEDE · COEXIST · CONTRADICT · REJECT · REVIEW · MERGE)"]
    TRANS["Atomic State Transition + ProvenanceTracker"]
    DEP["Bounded DEPENDS_ON BFS -> NEEDS_REVIEW"]
  end

  API --> EXT --> NORM --> MATCH --> CLS --> TRANS --> DEP --> DB[("SQLAlchemy 2.0 (7 Tables)\nZero-Setup SQLite WAL (Default) / Optional PostgreSQL")]
  API --> QA["QueryUnderstanding -> 9-Signal HybridRetriever\n-> Attribute Gating & Citation Reconciliation"] --> DB
  API --> ARENA["Memory Arena\n(VectorRAGBaseline vs MemoryMesh)"]
```

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend API** | Python 3.11+, FastAPI `0.115.6`, Uvicorn, Pydantic v2 (`pydantic-settings`), HTTPX |
| **Database & ORM** | SQLAlchemy `2.0.27`, SQLite WAL (zero-setup default), PostgreSQL `psycopg2-binary` (optional) |
| **LLM & Embeddings** | `google-genai==1.66.0` (`gemini-2.5-flash`), deterministic `FallbackExtractor`, `sentence-transformers==2.7.0` (`all-MiniLM-L6-v2`, CPU PyTorch) + offline hash fallback |
| **Frontend UI** | React `18.3`, TypeScript `5.6`, Vite `5.4`, Tailwind CSS `3.4`, TanStack React Query `5.59`, React Flow `@xyflow/react`, Recharts, Lucide Icons, Vitest |
| **Deployment** | Multi-stage Dockerfiles, Nginx reverse proxy (`/api/` -> `backend:8000`), persistent `sqlite_data` volume |

---

## Benchmark Comparison Summary

The 28-case **Fresh Untouched Benchmark** (`evaluation/fresh_untouched_eval.json`, `snh-fresh-untouched-v1`) was frozen and evaluated once before tuning against it. The [packaged results](evaluation/reference_results/) retain each suite and run configuration:

| Suite & Configuration | MemoryMesh Factual Correctness | Fair Vector RAG Correctness | Stale-Answer Error (MM vs RAG) | Notes |
| :--- | :---: | :---: | :---: | :--- |
| **Original Untouched (`28` cases · `fallback` · `all-MiniLM-L6-v2`)** | **23 / 28 (82.14%)** | **10 / 28 (35.71%)** | **0.0%** vs **42.86%** | Preserved verbatim in `evaluation/reference_results/fresh_untouched_eval_fallback.json`, including `f_ooo_2` and `f_unsup_1` failures |
| **Original Untouched Gemini Subset (`9` cases · `gemini-2.5-flash` · `all-MiniLM-L6-v2`)** | **8 / 9 (88.89%)** | **3 / 9 (33.33%)** | **0.0%** vs **55.56%** | Paced `4.5s` for 15 RPM Free Tier (`fresh_untouched_eval_gemini.json`); `1` failure (`f_ooo_2`) |
| **Post-Fix Regression (`28` cases · `fallback` · `all-MiniLM-L6-v2`)** | **25 / 28 (89.29%)** | **10 / 28 (35.71%)** | **0.0%** vs **42.86%** | Not untouched: re-run on frozen dataset after fixing `f_ooo_2` and `f_unsup_1` (`100%` historical, `100%` unsupported rejection) |
| **Post-Fix Regression Gemini Subset (`9` cases · `gemini-2.5-flash` · `all-MiniLM-L6-v2`)** | **5 / 9 (55.56%) automated** · **9 / 9 agent-assisted semantic review** | **2 / 9 (22.22%)** | `44.44%` substring echo | `100%` lifecycle status (`9/9`); `4` responses triggered `expected_answer_excludes` by quoting `"migrated from ..."` verbatim |
| **Advanced Regression Lab (`72` cases · `snh-regression-v2` · `fallback` · `all-MiniLM-L6-v2`)** | **72 / 72 (100.0%)** | **17 / 72 (23.61%)** | **0.0%** vs **48.61%** | Used during development; updated from `18/72` after tightening unsupported attribute `us_6` |
| **Controlled Dev Suite (`22` cases · `m3-retrieval-v1`)** | **22 / 22 (100.0%)** | — | — | `96.21%` precision / `100%` recall (`all-MiniLM-L6-v2` live test) · `81.82%` precision / `100%` recall (`hash` offline test artifact) |

> See [COMPETITION_VALIDATION.md](COMPETITION_VALIDATION.md) and [FINAL_REPORT.md](FINAL_REPORT.md) for full denominators, category breakdowns, per-case manual Gemini review, and original preserved failures.

---

## Quick-Start Instructions (Local Development)

All commands assume your current working directory is the repository root.

### 1. Create Python Virtual Environment & Install Backend Dependencies

```bash
python -m venv .venv
```

Activate the virtual environment:
- **Windows (PowerShell):** `.\.venv\Scripts\Activate.ps1`
- **macOS / Linux:** `source .venv/bin/activate`

Install pinned backend dependencies from `backend/requirements.txt`:

```bash
pip install --upgrade pip
pip install -r backend/requirements.txt
```

### 2. Configure Backend Environment Safely

Copy `backend/.env.example` to `backend/.env` **only if `backend/.env` does not already exist** (so existing API keys or settings are never overwritten):

- **Windows (PowerShell):**
  ```powershell
  if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
  ```
- **macOS / Linux:**
  ```bash
  [ -f backend/.env ] || cp backend/.env.example backend/.env
  ```

Optional live LLM setup: edit `backend/.env` to set `GEMINI_API_KEY=<your-key>` with `LLM_PROVIDER=auto`. Leave `GEMINI_API_KEY` blank (or set `LLM_PROVIDER=fallback`) to run 100% offline with deterministic extraction and template QA. Zero database installation is needed — SQLite (`sqlite:///./memorymesh.db`) initializes automatically on startup.

### 3. Install Frontend Dependencies & Configure Environment Safely

```bash
cd frontend
npm install
```

Create `frontend/.env` only if missing:
- **Windows (PowerShell):**
  ```powershell
  if (-not (Test-Path .env)) { Copy-Item .env.example .env }
  ```
- **macOS / Linux:**
  ```bash
  [ -f .env ] || cp .env.example .env
  ```

Return to repository root (`cd ..`).

### 4. Start Backend & Frontend Locally

**Terminal 1 — FastAPI Backend (`http://127.0.0.1:8000`):**
```bash
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
- Interactive Swagger API Docs: `http://127.0.0.1:8000/docs`
- Health Check: `http://127.0.0.1:8000/api/v1/health`

**Terminal 2 — React + Vite Frontend (`http://127.0.0.1:5173`):**
```bash
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```
Open `http://127.0.0.1:5173` and use **Ingest Knowledge** (`/ingest`) to add real facts and documents, or explore side-by-side comparisons in **Memory Arena** (`/arena`).

---

## Reproducible Judge Demo

From the repository root, run:

```bash
docker compose -f compose.judge.yml up --build -d
```

Open [http://127.0.0.1:3001](http://127.0.0.1:3001) and follow the Project Atlas walkthrough on the dashboard. Each backend start creates a temporary SQLite database and ingests seven synthetic source events through the real pipeline. The demo uses the fallback extractor and hash embeddings, with no API keys required. The initial image build downloads the dependencies and bundled embedding model.

To reset only the isolated walkthrough, run `docker compose -f compose.judge.yml restart backend`. Stop it with `docker compose -f compose.judge.yml down`. See the [three-minute demo script](docs/DEMO_SCRIPT.md).

**Knowledge Replay** is available in the judge build and standard SQLite application. In Ask MemoryMesh, supply an exact entity, attribute, context, fact date, and knowledge cutoff. Replay matches claims against the latest snapshot visible at that cutoff and shows the source excerpt captured with it. SQLite records new snapshots on memory changes and takes one baseline when replay is first enabled on an existing database. Earlier cutoffs return `HISTORY_UNAVAILABLE`. The judge fixture uses a simulated arrival time so the same November 29 question shows Flask before the migration was reported and FastAPI afterward.

## Persistent Docker Compose Stack

The standard stack uses the `sqlite_data` volume and serves the Nginx frontend on port `3000`. A root `.env` is optional. Set `GEMINI_API_KEY` and `LLM_PROVIDER=auto` there if you need Gemini. Existing settings take precedence over the Compose defaults.

1. Start the stack:
   ```bash
   docker compose up -d --build
   ```
2. Verify `http://127.0.0.1:3000` (UI) and `http://127.0.0.1:3000/api/v1/health` (proxied backend).
3. The default configuration enables public demo mode. Shared mutations require valid `X-Admin-Key` authorization, while read-only exploration and isolated Arena runs remain accessible. Keep the admin key server-side.

---

## Verification & Evaluation Commands

```bash
# Backend regression suite (48 tests, offline deterministic fixture)
cd backend && python -m pytest -v && cd ..

# Frontend unit tests & production bundle build
cd frontend && npm test && npm run build && cd ..

# Controlled 22-case dev suite
python evaluation/run_evaluation.py --backend sentence_transformers --save

# Fair 72-case Advanced Regression Suite (MemoryMesh vs Vector RAG)
python evaluation/run_advanced_evaluation.py --backend sentence_transformers --save

# Post-fix regression on frozen 28-case dataset (writes ONLY to post_fix_fresh_regression_*.json)
python evaluation/run_fresh_evaluation.py --backend sentence_transformers --llm fallback --save
python evaluation/run_fresh_evaluation.py --backend sentence_transformers --llm gemini --gemini-subset --max-scenarios 3 --pace-seconds 4.5 --save
```

The six [packaged reference reports](evaluation/reference_results/) are byte-for-byte copies of the recorded results. Both original untouched views always read their packaged copies. CLI reruns write to the ignored `evaluation/results/` directory. Evaluation runs triggered through the API are stored in the active database.

---

## API Documentation

Interactive OpenAPI schemas are served at `/docs`. Core `/api/v1` endpoints:

| Endpoint | Method | Purpose | Public Safety Guard |
| :--- | :---: | :--- | :--- |
| `/api/v1/health` | `GET` | Service status, DB health, LLM/embedding mode, safe demo posture flags | Read-only (no secrets exposed) |
| `/api/v1/memories/ingest` | `POST` | Extract atomic facts, run 7-way classifier, link `DEPENDS_ON` edges | Rate-limited; blocked in `PUBLIC_DEMO_MODE` without `X-Admin-Key` |
| `/api/v1/memories`, `/{id}`, `/{id}/detail` | `GET` | Browse memories, filter by status/entity/context, inspect provenance | Read-only |
| `/api/v1/query` | `POST` | Grounded QA with temporal routing, `[uuid]` citations, attribute gating | Rate-limited |
| `/api/v1/knowledge/replay` | `POST` | Match an exact entity, attribute, and context at both a fact date and a knowledge cutoff | Read-only, SQLite |
| `/api/v1/conflicts`, `/{id}` | `GET` | List open/resolved conflicts & inspect side-by-side claims | Read-only |
| `/api/v1/conflicts/{id}/resolve` | `POST` | Manual resolution (`ACCEPT_INCOMING`, `REJECT_INCOMING`, `MARK_COEXIST`, `CONFIRM_DOWNSTREAM`) | Blocked in `PUBLIC_DEMO_MODE` without `X-Admin-Key` |
| `/api/v1/dashboard/summary`, `/graph`, `/timeline` | `GET` | KPI counters, React Flow graph nodes/edges, chronological timeline | Read-only |
| `/api/v1/impact/{memory_id}`, `/impact/preview` | `GET`/`POST` | Real 4-hop downstream `DEPENDS_ON` impact & non-mutating hypothetical preview | Read-only / non-mutating |
| `/api/v1/arena/presets`, `/arena/compare` | `GET`/`POST` | Isolated ephemeral side-by-side `VectorRAGBaseline` vs `MemoryMesh` runs | Rate-limited; isolated ephemeral SQLite per request |
| `/api/v1/demo/reset` | `POST` | Reset database tables (clear all memories, sources, entities, and conflicts) | Guarded by `ALLOW_DESTRUCTIVE_DEMO_ROUTES`, `PUBLIC_DEMO_MODE`, & `X-Admin-Key` |
| `/api/v1/evaluations/*` | `GET`/`POST` | View saved Dev/Regression/Untouched/Gemini reports or trigger runs | `POST .../run` guarded by admin/destructive toggle |

---

## Submission Materials & Known Limitations

- **Judge Demo Script:** [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) *(3-minute flow, 60s pitch, offline backup)*
- **5-Minute Presentation Outline:** [docs/PRESENTATION_OUTLINE.md](docs/PRESENTATION_OUTLINE.md)
- **Technical Interview Q&A:** [docs/TECHNICAL_QA.md](docs/TECHNICAL_QA.md)
- **Submission Checklist:** [docs/SUBMISSION_CHECKLIST.md](docs/SUBMISSION_CHECKLIST.md)
- **Validation & Architecture Reports:** [COMPETITION_VALIDATION.md](COMPETITION_VALIDATION.md), [FINAL_REPORT.md](FINAL_REPORT.md), [FINAL_AUDIT.md](FINAL_AUDIT.md) *(preserved historical pre-upgrade audit)*, and [docs/DEVELOPER_GUIDE.md](docs/DEVELOPER_GUIDE.md)

### Known Limitations
1. **Fallback Grammar Coverage:** In offline `fallback` mode, regex extraction misses rare phrasing (`f_ctx_3`, e.g., *"The Timberline reporting service uses DuckDB"*); live `gemini-2.5-flash` handles open-domain phrasing cleanly (~`2.0s` avg vs `~27 ms` fallback latency, subject to Free Tier `15 RPM` limits).
2. **Uncalibrated Heuristic Confidence:** Confidence scores represent deterministic heuristic weights (`is_calibrated: false`), not empirically calibrated probabilities.
3. **Strict Substring Scoring on Grounded Explanations:** `expected_answer_excludes` token checks penalize accurate Gemini answers that quote `"migrated from <old>"` verbatim from stored `evidence_text`.
4. **Shared Database Write Scope:** The standard Compose defaults enable `PUBLIC_DEMO_MODE=true` and `TRUST_UNAUTHENTICATED_SOURCE_TYPES=false`. The application uses a single shared workspace.

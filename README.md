# MemoryMesh — Conflict-Aware Long-Term AI Memory

Built for **SpectoV National Hackathon (SNH-AI-03)**.

> *"MemoryMesh doesn't simply remember what you said. It tracks what changed, what conflicts, when information was valid, and why it believes something."*

## Architecture Overview

```mermaid
flowchart LR
  UI["React 18 + Vite Console (frontend/)"] -->|"/api/v1 HTTP/JSON"| API["FastAPI Router (backend/app/api/)"]
  API --> SEC["Security Guards (Admin Key + Rate Limiter)"]
  SEC --> EXT["FactExtractor (Gemini 2.5 Flash | FallbackExtractor) + Anti-Hallucination & Injection Guards"]
  EXT --> NORM["Normalizer + Bi-Temporal Resolver"]
  NORM --> MATCH["Matcher (Deterministic + all-MiniLM-L6-v2)"]
  MATCH --> CLS["7-Way Conflict Classifier"]
  CLS --> TRANS["Atomic State Transition + Provenance Tracker"]
  TRANS --> DEP["Bounded DEPENDS_ON Impact Tracker"]
  TRANS --> DB[("SQLAlchemy 2.0 (SQLite Zero-Setup Default / Optional PostgreSQL)")]
  API --> RET["QueryUnderstanding + 9-Signal HybridRetriever + GroundedQAService"]
  RET --> DB
  API --> ARENA["Memory Arena (VectorRAGBaseline vs MemoryMesh)"]
```

## Core & Competitive Capabilities

- **Live Gemini & Deterministic Extraction:** Structured Gemini (`gemini-2.5-flash`) extraction and grounded QA when `GEMINI_API_KEY` is configured (`LLM_PROVIDER=auto`), with graceful automatic fallback (`FallbackExtractor` and deterministic template QA) on API errors or offline execution.
- **7-Way Deterministic Conflict Engine:** `INSERT`, `DUPLICATE_MERGE`, `SUPERSEDE`, `COEXIST`, `CONTRADICT`, `REJECT`, and `REVIEW`, decoupled cleanly from database transactions (`backend/app/services/conflict_engine/classifier.py`).
- **Bi-Temporal Validity & Out-of-Order Protection:** Half-open `[valid_from, valid_to)` intervals (`EXACT_DATE`, `APPROXIMATE`, `FUTURE`, `UNKNOWN`), never inventing missing dates or falling back to machine clocks without an explicit `reference_date`.
- **Memory Arena (`/arena`):** Fair side-by-side comparison between conventional append-only Vector RAG (`VectorRAGBaseline`) and MemoryMesh using identical statements, ordering, `all-MiniLM-L6-v2` embeddings, equivalent `source_type` / `reported_at` metadata, equal `top_k` budget, and shared LLM generation (`backend/app/services/arena/`).
- **Memory Impact Analysis (`/impact`):** Automatic `DEPENDS_ON` linking (`deployment`, `backend_framework`, `cache`, `runtime_version`), cycle-safe bounded BFS (`max_hops`) flagging affected downstream memories as `NEEDS_REVIEW`, plus non-mutating change preview (`POST /api/v1/impact/preview`).
- **Explainable Memory Decisions:** Every ingestion decision exposes matched candidate memories, context comparison, temporal overlap, deterministic rule identifiers, state transitions, created relationships, and uncalibrated heuristic confidence components.
- **Memory Poisoning & Public-Access Guards:** Guards against low-reliability sources, prompt injection / inline authority spoofing, same-source duplicate repetition confidence inflation, contradictory temporal intervals (`valid_from >= valid_to`), unauthenticated destructive resets (`ADMIN_API_KEY` / `ALLOW_DESTRUCTIVE_DEMO_ROUTES`), and runaway LLM endpoint calls (`LLM_RATE_LIMIT_PER_MINUTE`).
- **Evaluation Lab (`/evaluation`):** Exposes all 4 benchmark suites—preserved **28-case Fresh Untouched Benchmark** (`evaluation/fresh_untouched_eval.json`), **9-case Live Gemini Untouched Subset**, **72-case Advanced Regression Suite** (`evaluation/heldout_benchmark.json`), and **22-case Dev Suite** (`evaluation/test_cases.json`)—with separate post-fix regression boxes and query-only vs end-to-end latency disclosures.

---

## Running Locally (Backend + Frontend)

### 1. Start the FastAPI Backend (Port `8000`)
```powershell
cd e:\SNH\backend
copy .env.example .env   # Optionally set GEMINI_API_KEY=... (never commit .env)
python -m uvicorn app.main:app --reload
```
- API Docs: `http://127.0.0.1:8000/docs`
- Health Check: `http://127.0.0.1:8000/api/v1/health`

### 2. Start the React Frontend (Port `5173`)
```powershell
cd e:\SNH\frontend
copy .env.example .env
npm install
npm run dev
```
Open `http://127.0.0.1:5173` in your browser.

### 3. Containerized Stack (`docker-compose.yml` — Zero-Setup SQLite Default)
```powershell
cd e:\SNH
copy .env.production.example .env   # Configure GEMINI_API_KEY (optional), PUBLIC_DEMO_MODE=true, TRUST_UNAUTHENTICATED_SOURCE_TYPES=false, ADMIN_API_KEY
docker compose up -d --build
```
Open `http://127.0.0.1:3000` (Nginx serves the React production bundle and proxies `/api/` to FastAPI with persistent SQLite volume `sqlite_data:/workspace/data`).

---

## Verification & Measured Benchmarks

```powershell
# Backend tests (48 tests, deterministic offline fixture)
cd e:\SNH\backend
python -m pytest -v

# Frontend unit tests & production build
cd e:\SNH\frontend
npm test
npm run build

# Controlled 22-case dev benchmark (real all-MiniLM-L6-v2 embeddings)
cd e:\SNH
python evaluation/run_evaluation.py --backend sentence_transformers --save

# Fair 72-case Advanced Regression Suite (MemoryMesh vs Vector RAG)
cd e:\SNH
python evaluation/run_advanced_evaluation.py --backend sentence_transformers --save

# Fresh Untouched 28-case Evaluation (fallback & live Gemini 3-scenario subset)
python evaluation/run_fresh_evaluation.py --backend sentence_transformers --llm-mode fallback --save
python evaluation/run_fresh_evaluation.py --backend sentence_transformers --llm-mode gemini --gemini-subset --max-scenarios 3 --pace-seconds 4.5 --save
```

| Benchmark | MemoryMesh | Fair Vector RAG | Notes |
| :--- | :---: | :---: | :--- |
| **Fresh Untouched (28 cases, fallback)** | **23/28 (82.14%)** · `0.0%` stale | **10/28 (35.71%)** · `42.86%` stale | Unfamiliar entities, never tuned (`all-MiniLM-L6-v2`) |
| **Fresh Untouched Subset (9 cases, Gemini `2.5-flash`)** | **8/9 (88.89%)** · `0.0%` stale | **3/9 (33.33%)** · `55.56%` stale | Same LLM & metadata, paced `4.5s` for 15 RPM Free Tier |
| **Advanced Regression (72 cases, fallback)** | **72/72 (100.0%)** · `0.0%` stale | **17/72 (23.61%)** · `48.61%` stale | Relabeled `snh-regression-v2` after fair baseline scoring audit |
| **Controlled Dev Suite (22 cases)** | **22/22 (100.0%)** | — | Retrieval P/R verified (`96.21% / 100.0%` hash; `all-MiniLM-L6-v2` supported) |

---

## Documentation & Operational Notes

- **[COMPETITION_VALIDATION.md](COMPETITION_VALIDATION.md):** Complete competition audit—live Gemini verification, fair RAG audit, fresh untouched benchmark analysis, 9-step live demo E2E trace, Playwright browser verification, and public-deployment security review.
- **[FINAL_REPORT.md](FINAL_REPORT.md):** Technical architecture report, threat model, presentation outline, and judge Q&A prep.
- **[docs/DEVELOPER_GUIDE.md](docs/DEVELOPER_GUIDE.md):** Concise code map, data flow, extension points, and production deployment controls (`ADMIN_API_KEY`, `ALLOW_DESTRUCTIVE_DEMO_ROUTES`, `PUBLIC_DEMO_MODE`, `TRUST_UNAUTHENTICATED_SOURCE_TYPES`, `LLM_RATE_LIMIT_PER_MINUTE`).
- **Docker Compose Verification Note:** `docker compose config -q` validated the zero-setup SQLite stack configuration cleanly; full container build/runtime startup requires an active Docker Engine daemon (Docker Desktop Linux engine was stopped on the validation Windows host).
- **Browser Automation Note:** Headless Chrome Playwright verified the live Vite (`127.0.0.1:5173`) + FastAPI (`127.0.0.1:8000`) application across all updated routes (`/` dark & light, `/arena`, `/ask`, `/conflicts`, `/graph`, `/impact`, `/evaluation`) with live `gemini-2.5-flash` + SQLite and `0` console/page/HTTP>=400 errors.

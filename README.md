# MemoryMesh — Conflict-Aware Long-Term AI Memory

Built for **SpectoV National Hackathon (SNH-AI-03)**.

> *"MemoryMesh doesn't simply remember what you said. It tracks what changed, what conflicts, when information was valid, and why it believes something."*

## Architecture Overview

```mermaid
flowchart LR
  UI["React 18 + Vite Console (frontend/)"] -->|"/api/v1 HTTP/JSON"| API["FastAPI Router (backend/app/api/)"]
  API --> EXT["FactExtractor (GeminiExtractor | FallbackExtractor) + Anti-Hallucination & Injection Guards"]
  EXT --> NORM["Normalizer + Bi-Temporal Resolver"]
  NORM --> MATCH["Matcher (Deterministic + all-MiniLM-L6-v2)"]
  MATCH --> CLS["7-Way Conflict Classifier"]
  CLS --> TRANS["Atomic State Transition + Provenance Tracker"]
  TRANS --> DEP["Bounded DEPENDS_ON Impact Tracker"]
  TRANS --> DB[("SQLAlchemy 2.0 (SQLite / PostgreSQL 16)")]
  API --> RET["QueryUnderstanding + 9-Signal HybridRetriever + GroundedQAService"]
  RET --> DB
  API --> ARENA["Memory Arena (VectorRAGBaseline vs MemoryMesh)"]
```

## Core & Competitive Capabilities

- **7-Way Deterministic Conflict Engine:** `INSERT`, `DUPLICATE_MERGE`, `SUPERSEDE`, `COEXIST`, `CONTRADICT`, `REJECT`, and `REVIEW`, decoupled from database transactions (`backend/app/services/conflict_engine/classifier.py`).
- **Bi-Temporal Validity & Out-of-Order Protection:** Half-open `[valid_from, valid_to)` intervals (`EXACT_DATE`, `APPROXIMATE`, `FUTURE`, `UNKNOWN`), never inventing missing dates or falling back to machine clocks without explicit `reference_date`.
- **Memory Arena (`/arena`):** Fair side-by-side comparison between conventional append-only Vector RAG and MemoryMesh using identical input order, shared `all-MiniLM-L6-v2` embeddings, equal top-k budget, latency tracking, and ground-truth scoring (`backend/app/services/arena/`).
- **Memory Impact Analysis (`/impact`):** Automatic `DEPENDS_ON` linking (`deployment`, `backend_framework`, `cache`, `runtime_version`), cycle-safe bounded BFS (`max_hops`) flagging affected downstream memories as `NEEDS_REVIEW`, plus non-mutating change preview (`POST /api/v1/impact/preview`).
- **Explainable Memory Decisions:** Every ingestion decision exposes matched candidate memories, context comparison, temporal overlap, deterministic rule identifiers, state transitions, created relationships, and uncalibrated heuristic confidence components.
- **Memory Poisoning Resistance:** Guards against low-reliability sources, prompt injection / inline authority spoofing, same-source duplicate repetition confidence inflation, and contradictory temporal intervals (`valid_from >= valid_to`).
- **Advanced Evaluation Lab (`/evaluation`):** Includes both the **22-case Controlled Dev Suite** (`evaluation/test_cases.json`) and a **72-case Held-Out Benchmark** (`evaluation/heldout_benchmark.json`) across 12 categories (including a 6-case LongMemEval-compatible subset) comparing MemoryMesh against Conventional Vector RAG.

---

## Running Locally (Backend + Frontend)

### 1. Start the FastAPI Backend (Port `8000`)
```powershell
cd e:\SNH\backend
copy .env.example .env   # Optionally add GEMINI_API_KEY=...
uvicorn app.main:app --reload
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

### 3. Containerized Stack (`docker-compose.yml`)
```powershell
cd e:\SNH
copy .env.production.example .env
docker compose up -d --build
```
Open `http://127.0.0.1:3000` (Nginx serves the React app and proxies `/api/` to FastAPI + PostgreSQL 16).

---

## Verification & Benchmarks

```powershell
# Backend tests (44 tests)
cd e:\SNH\backend
pytest -v

# Frontend unit tests & production build
cd e:\SNH\frontend
npm test
npm run build

# Controlled 22-case dev benchmark (real all-MiniLM-L6-v2 embeddings)
cd e:\SNH
python evaluation/run_evaluation.py --backend sentence_transformers --save

# Held-out 72-case MemoryMesh vs Vector RAG benchmark
cd e:\SNH
python evaluation/run_advanced_evaluation.py --backend sentence_transformers --save
```

---

## Current Operational Status & Known Limitations

1. **LLM Mode (`auto` -> `fallback` without key):** When `GEMINI_API_KEY` is empty in `backend/.env`, `LLM_PROVIDER=auto` runs deterministic `FallbackExtractor` and template `GroundedQAService` (reflected live on `/api/v1/health` and the sidebar badge). Live Gemini API calls require supplying a valid `GEMINI_API_KEY`.
2. **Deterministic Query Understanding:** `QueryUnderstandingService` uses deterministic regex/entity/temporal parsing rather than an LLM call; open-domain paraphrases rely on semantic embedding similarity (`all-MiniLM-L6-v2`).
3. **Docker Compose Runtime:** `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, and `frontend/nginx.conf` pass static Compose config validation; full multi-container Docker startup should be smoke-tested on a host with Docker Desktop running if deploying via containers.
4. **Full Engineering Report:** See [FINAL_REPORT.md](FINAL_REPORT.md) for architecture details, threat model, benchmark results, demo script, presentation outline, and technical Q&A.

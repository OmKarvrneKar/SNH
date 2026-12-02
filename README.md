# MemoryMesh — Conflict-Aware Long-Term AI Memory

Built for **SpectoV National Hackathon (SNH-AI-03)**.

> *"MemoryMesh doesn't simply remember what you said. It tracks what changed, what conflicts, when information was valid, and why it believes something."*

## Implemented Milestones (1–4)

- **Milestone 1:** Repository scaffold, Pydantic settings, 7-table SQLAlchemy 2.0 schema with composite indexes, and `/api/v1/health`.
- **Milestone 2:** Hybrid fact extraction (`GeminiExtractor` + deterministic `FallbackExtractor`), anti-hallucination date/evidence guards, canonical normalization, bi-temporal resolution, deterministic + `all-MiniLM-L6-v2` matching, 7-way conflict classifier (`INSERT`, `DUPLICATE_MERGE`, `SUPERSEDE`, `COEXIST`, `CONTRADICT`, `REJECT`, `REVIEW`), atomic persistence, and provenance tracking.
- **Milestone 3:** Query understanding (8 intents), 9-signal configurable hybrid retrieval, conflict-aware grounded QA (`POST /api/v1/query`), manual conflict resolution (`GET /conflicts/{id}`, `POST /conflicts/{id}/resolve`), and repeatable evaluation runner (`evaluation/run_evaluation.py`).
- **Milestone 4:** Full-stack React + TypeScript + Tailwind developer console (`frontend/`) with Dashboard, Project Atlas Demo loader, Memory Explorer + Detail Drawer, Ingestion Console, Conflict Resolution Center, Ask MemoryMesh QA, Memory Timeline, Interactive React Flow Memory & Provenance Graph, and Recharts Evaluation Dashboard.

---

## Running Locally (Backend + Frontend)

### 1. Start the FastAPI Backend (Port `8000`)
```powershell
cd e:\SNH\backend
copy .env.example .env
uvicorn app.main:app --reload
```
API docs: `http://127.0.0.1:8000/docs` · Health: `http://127.0.0.1:8000/api/v1/health`

### 2. Start the React Frontend (Port `5173`)
```powershell
cd e:\SNH\frontend
copy .env.example .env
npm install
npm run dev
```
Open `http://127.0.0.1:5173` in your browser.

---

## 2–3 Minute Judge Demo Flow

1. On **Dashboard**, click **Load Project Atlas Demo** (`POST /api/v1/demo/load`) to ingest Bottle (`2024–2025`), Flask + PostgreSQL + Render, the Nov 28, 2026 Flask $\rightarrow$ FastAPI migration, the Django admin service context, and the hedged Node.js review claim through the real pipeline.
2. Open **Memories** to filter by status/context/date and click any row to inspect original claim, temporal validity, provenance sources, and relationships.
3. Open **Ingest Information** to submit a new claim (or conflicting statement) and inspect the 7-way decision badge, rule trace, and resulting memory links.
4. Open **Ask MemoryMesh** to ask current, historical (`before November 28, 2026`), admin-context, Node.js uncertainty, explanation, and evidence questions—click `[memory_id]` citations directly in the answer.
5. Open **Timeline** and **Memory Graph** to inspect historical transitions and React Flow relationship edges (`SUPERSEDES`, `COEXISTS_WITH`, `CONFLICTS_WITH`, `SUPPORTS`).
6. Open **Conflicts**, review the open Node.js claim side-by-side against FastAPI, and resolve it manually (`Reject Incoming`, `Accept Incoming`, or `Mark Coexistence`) with an explanation.
7. Open **Evaluation** to inspect measured benchmark accuracy and latency (`22` controlled cases).

---

## Tests & Evaluation

Backend unit, integration, API, and evaluation tests:
```powershell
cd e:\SNH\backend
pytest -v
```

Standalone evaluation CLI:
```powershell
cd e:\SNH
python evaluation/run_evaluation.py --save
```

Frontend typecheck & production build:
```powershell
cd e:\SNH\frontend
npm run build
```

---

## Known Incomplete / Deferred Features

1. **Downstream `DEPENDS_ON` Propagation (`NEEDS_REVIEW`):** The `DEPENDS_ON` enum and graph rendering exist, while automatic multi-hop downstream review flagging on `SUPERSEDE` is not yet enabled.
2. **Containerized / Online Cloud Deployment (`docker-compose.yml`):** Local backend + Vite dev/preview work cleanly; Dockerfiles, PostgreSQL Compose profile, and hosted cloud deployment are deferred to the next stage.
3. **Live External Gemini API Run:** `GeminiExtractor` and Gemini QA formulation are validated with strict schemas and mocked failure/hallucination tests; live external Gemini calls require supplying `GEMINI_API_KEY` in `backend/.env`.

# MemoryMesh — Final Hackathon Submission Checklist (`SNH-AI-03`)

- [x] **Feature Freeze Applied:** No new experimental features or architectural rewrites after validation freeze.
- [x] **Core SNH-AI-03 Requirements Verified:**
  - [x] Long-term persistence (SQLAlchemy 2.0, 7 tables, zero-setup SQLite WAL locally & in Docker Compose volume)
  - [x] 7-way conflict detection (`INSERT`, `DUPLICATE_MERGE`, `SUPERSEDE`, `COEXIST`, `CONTRADICT`, `REJECT`, `REVIEW`)
  - [x] Genuine contradiction demo (`Sanic` vs `Tornado` on `service:atlas_billing_service`)
  - [x] Migration and history (`Bottle` in 2024, `Flask -> FastAPI`, `BEFORE <date>` and `AS_OF` queries)
  - [x] Context-aware coexistence (`service:atlas_admin_service` `Django` alongside `scope:default` `FastAPI`)
  - [x] Hedged rumor quarantine (`Node.js` under `backend_technology` -> `PENDING_REVIEW`) & prompt-injection guards
  - [x] Dependency propagation (`DEPENDS_ON` -> `NEEDS_REVIEW`) + non-mutating `FastAPI -> Litestar` preview
  - [x] Citation integrity (`_reconcile_citations_and_evidence`) & attribute-aware `NOT_FOUND` gating
- [x] **Benchmarks & Anti-Leakage:**
  - [x] `evaluation/fresh_untouched_eval.json` (`28` cases) preserved frozen and never tuned against
  - [x] Original untouched results preserved (`23/28` fallback, `8/9` live Gemini `2.5-flash`) vs fair Vector RAG (`10/28`, `3/9`)
  - [x] Post-fix regressions saved separately. Agent-assisted review of the Gemini responses is separate from automated scoring.
  - [x] Controlled 22-case (`22/22`) and Advanced Regression 72-case (`72/72` vs `17/72`) verified
- [x] **Deployment & Safety Verification:**
  - [x] `backend`: `python -m pytest -v` (`48/48` passed)
  - [x] `frontend`: `npm test` (`3/3` passed) and `npm run build` clean
  - [x] `docker compose -f compose.judge.yml up --build -d` launches the isolated Atlas walkthrough on port `3001`. The demo works with fallback extraction and hash embeddings.
  - [x] Zero secrets (`GEMINI_API_KEY`, `ADMIN_API_KEY`) in `.gitignore`d `.env` / `frontend/dist`
- [x] **Submission Artifacts Ready:**
  - [x] `README.md` (with repo-relative screenshots, setup steps, benchmarks, API table, limitations)
  - [x] `docs/DEMO_SCRIPT.md`, `docs/PRESENTATION_OUTLINE.md`, `docs/TECHNICAL_QA.md`, `docs/DEVELOPER_GUIDE.md`, `docs/SUBMISSION_CHECKLIST.md`
  - [x] `FINAL_REPORT.md`, `COMPETITION_VALIDATION.md`, `FINAL_AUDIT.md` *(historical pre-upgrade snapshot)*
  - [x] All six preserved benchmark reports are available from a fresh checkout in `evaluation/reference_results/`.
  - [ ] Fill in entrant details and assigned project ID in the presentation, then upload the final file.
  - [ ] Record the demo in five minutes or less and verify the repository, presentation, and video links before submitting.


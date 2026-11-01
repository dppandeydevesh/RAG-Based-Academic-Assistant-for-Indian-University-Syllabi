# Engineering instructions

## Project and scope

Build the G62 / GLA University B.Tech major project, **RAG-Based Academic Assistant for Indian University Syllabi**, for the 30 November 2026 deadline. Keep the code explainable in a student viva and the knowledge base limited to three or four approved subjects. Read `STATUS.md` before work and update it after each session.

The initial checkpoint is scaffold + tested ingestion + the next milestone plan. It is complete, and the next plan was presented on 1 November 2026. Continue building locally across the remaining modules.

## Fixed stack

- One Python 3.11+ FastAPI backend; plain Python RAG with PyMuPDF, python-docx, and pytesseract. No LangChain, LlamaIndex, or separate Node backend.
- Gemini embeddings by default; configurable BAAI/bge-small-en-v1.5 fallback through sentence-transformers.
- Qdrant local mode behind a vector-store interface; rank_bm25 plus reciprocal rank fusion; optional rerank.
- Gemini behind `LLMClient`; SQLite metadata/auth; JWT roles `student` and `admin` (faculty).
- React + Vite frontend. All secrets and switches in `.env`; commit only `.env.example`.

## Evidence and safety

- Answer only from supplied sources. Return citations with file, unit, page, and snippet. Refuse unsupported questions with exactly `Not found in the provided sources`.
- Never invent academic content, citations, experimental metrics, or test results. Label synthetic material and unverified behavior clearly.
- Do not expose ingestion over HTTP until admin authentication is implemented. Keep the initial CLI local.
- Commit only original synthetic/sample material. Faculty/team documents, keys, caches, indices, and local databases must remain ignored.
- Keep page provenance explicit: DOCX logical pages are not verified physical pages. Use PDF for exact page citations.
- Handle malformed documents, empty OCR, missing credentials, timeouts, and rate limits with actionable errors. Add retries/backoff when implementing provider clients.
- Cache embeddings on disk, batch requests, and reuse unchanged documents when indexing is implemented.

## Working conventions

- Preserve working code. Choose the simplest reasonable interpretation and record ambiguities in `docs/decisions.md`; ask only when blocked.
- Small conventional commits on `codex/` feature branches, one feature per commit group. Do not push or deploy without authorization.
- This is a shared GitHub project: contributors submit focused module PRs, review each other's changes, and merge accepted work into the shared default branch. Our work follows the same PR workflow.
- The user has confirmed responsibility for implementing all five modules locally. Organize focused module commits and handoff notes so teammates can test, understand, and submit their respective PRs later. Record actual authorship, validation, and reviews accurately; do not invent contributions or reviews.
- The user has chosen Antigravity for bounded local implementation tasks, with Codex independently reviewing every result and running checks. Give Antigravity one milestone at a time; record implementation and review authorship separately.
- Coordinate shared contracts/configuration through documented interfaces. Keep implementation local; the user will distribute module handoffs and manage later publication unless they explicitly request us to push.
- Inspect the shared remote/default branch before publishing. If remote history differs from this initially empty local repository, integrate the feature onto that history; never force-push or overwrite teammates' commits.
- Before merging a requested PR, inspect its latest diff, tests, review state, and conflicts. Merge only when authorized and the agreed checks/review are satisfied. See `CONTRIBUTING.md`.
- Type hints and docstrings on public functions; small, readable modules with clean interfaces.
- Keep `make test` green. Test ingestion/chunking now and retrieval ranking/refusal when those features are added.
- Use `make lint` for formatting and lint checks. Test actual OCR with `make test-ocr` when Tesseract is installed.
- Do not claim a scaffold or skipped test is a completed feature.

## Run commands

- `make setup`: create `.venv` and install locked Python dependencies.
- `make test`: offline deterministic backend tests.
- `make test-ocr`: real local Tesseract integration test.
- `make lint`: Ruff checks and format verification.
- `make sample`: generate original synthetic documents.
- `make ingest-sample`: run the local ingestion CLI on the sample PDF.
- `make run`: development FastAPI server, loopback only.
- `make frontend-install`, `make frontend-dev`, `make frontend-build`: React/Vite scaffold commands.
- `make eval`: evaluation entry point; until the evaluation milestone it must fail clearly rather than report invented metrics.

## Module ownership

1. Data and ingestion: `backend/app/ingestion`, `data`.
2. RAG core: `backend/app/retrieval`, `backend/app/generation`.
3. Backend/auth/admin: `backend/app/api`, `backend/app/config.py`, `backend/app/main.py`.
4. Frontend: `frontend`.
5. Evaluation/testing/docs: `eval`, `backend/tests`, `docs`, root setup and status.

Complete MUST features before PYQ analytics and practice generation. Hinglish is optional only after all required work is implemented and tested. Preserve the requested evaluation comparisons and human review of all draft questions; sample smoke tests are not final evaluation evidence.

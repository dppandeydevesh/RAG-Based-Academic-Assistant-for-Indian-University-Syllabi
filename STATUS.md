# Project status

Last updated: 1 November 2026 (Asia/Kolkata).

## Initial inspection

- On 22 October, the local repository contained only `.git`, with no source files or commits to preserve. The initial local branch was `master`.
- On 24 October, the user supplied the shared GitHub repository. Its `main` then contained initial commit `e07b1f4` and an introductory README. That project description is preserved in the expanded README.
- On 1 November, refreshed `origin/main` at `ae18f3a`, which adds the team's CodeQL workflow. Our local feature branch now includes that shared history.
- `origin` now points to `https://github.com/dppandeydevesh/RAG-Based-Academic-Assistant-for-Indian-University-Syllabi.git`.
- The ingestion verification below used Python 3.13.9, Tesseract 5.5.1, and the committed Python/npm lockfiles on 23–24 October. The subsequent changes are documentation/whitespace and CodeQL configuration; ingestion code is unchanged.
- No faculty material, approved subject list, Gemini credentials, or reviewed evaluation questions have been supplied.

## Done

- Created project instructions and the prescribed backend/frontend/evaluation/data/docs module boundaries.
- Implemented local PDF/DOCX ingestion: physical PDF pages, explicit DOCX logical-page provenance, bounded OCR fallback, conservative cleaning, page/unit/topic chunking, overlap, validated tags, stable IDs, atomic JSON output, and content/configuration-addressed cache.
- Added original synthetic PDF/DOCX/scan generators and tests for extraction, ranking-independent chunk boundaries, metadata conflicts, bad/empty files, resource limits, OCR failures, and cache reuse/invalidation.
- `make test`: **52 passed**, with the real OCR test deliberately deselected.
- `make test-ocr`: **1 passed** using the actual local Tesseract executable on an image-only PDF.
- `make lint`: passed; frontend `npm run build`: passed (Vite 8.3.5).
- Real local HTTP smoke check: `GET /health` returned 200 with `rag_status=not_implemented`; the temporary server was stopped.
- CLI demo: synthetic PDF produced 2 pages / 4 chunks; repeating generation + ingestion returned `cache_hit=true`. DOCX produced 2 logical pages / 4 chunks with provenance warnings. The scanned PDF produced 1 page / 2 OCR chunks.
- Rendered and visually inspected both synthetic PDF pages and both DOCX-rendered pages. Layouts were legible and unclipped.
- Verified secret/raw-data/cache/generated-output ignore rules and `git diff --check`.
- Rebased the local feature commits onto the latest fetched `origin/main`; shared GitHub history and the project description are preserved.
- Filled the incoming CodeQL workflow's empty language matrix with Python and JavaScript/TypeScript, using no-build analysis. The change is local for PR review; no GitHub CodeQL execution is claimed.
- Added setup, architecture (Mermaid), decisions, demo outline, next-milestone plan, contribution guide, PR template, and a prepared ingestion PR description.
- `make eval` returns exit 2 with an explicit not-implemented message; no evaluation metrics have been invented.

## In progress

- The initial ingestion checkpoint is complete. Its next milestone plan was presented on 1 November.
- The user confirmed that we will implement all five modules locally and prepare role-based handoffs for teammates. Begin indexing/retrieval/generation next; remote publication is deferred to the user's later workflow.

## Blocked / not verified

- Rechecked GitHub access on 1 November: the connector reports `push=false`; local `gh` is signed in as `PrakharD2309` with `viewerPermission=READ`. Publication requires collaborator write access or authentication as an authorized account. No branch push, PR creation, or merge has been performed.
- Embeddings, Qdrant/SQLite, BM25/RRF/reranking, Gemini generation/refusal, JWT auth, `/ask`, `/subjects`, protected `/ingest`, working chat/upload UI, evaluation scripts/test set/results, analytics, and practice generation are not implemented yet.
- DOCX pagination is logical, not verified physical pagination. OCR can misread unit labels; unresolved headings stay unassigned rather than guessed. Complex PDF layouts and mixed text/image pages require source QA.
- Recorded test runs passed with upstream PyMuPDF SWIG and Starlette/httpx deprecation warnings. Python 3.11 and CI/Linux/CodeQL runs have not been verified in this session.
- Real-corpus evaluation and live Gemini verification require authorized team/faculty material and credentials. Synthetic tests do not establish answer quality.

## Next

- Implement cached Gemini/BGE embeddings, Qdrant indexing, hybrid retrieval, and a basic `/ask` path with validated citations/refusal, then auth/UI and the evaluation harness.
- Keep each module explainable, independently reviewable, and accompanied by truthful handoff/test instructions. Keep the work local until publication is explicitly requested.

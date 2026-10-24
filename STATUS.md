# Project status

Last updated: 24 October 2026 (Asia/Kolkata).

## Initial inspection

- On 22 October, the local repository contained only `.git`, with no source files or commits to preserve. The initial local branch was `master`.
- On 24 October, the user supplied the shared GitHub repository. Its `main` branch contains initial commit `e07b1f4` and an introductory README. That project description is preserved in the expanded README.
- `origin` now points to `https://github.com/dppandeydevesh/RAG-Based-Academic-Assistant-for-Indian-University-Syllabi.git`.
- Verification used Python 3.13.9, Tesseract 5.5.1, and the committed Python/npm lockfiles.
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
- Added setup, architecture (Mermaid), decisions, demo outline, next-milestone plan, contribution guide, PR template, and a prepared ingestion PR description.
- `make eval` returns exit 2 with an explicit not-implemented message; no evaluation metrics have been invented.

## In progress

- Finalizing reviewable local commits on `codex/ingestion-foundation` against the shared `main` history.
- The next milestone plan is ready for the user's review. Module ownership among individual collaborators remains to be confirmed.

## Blocked / not verified

- GitHub connector permissions and local `gh repo view` both report read-only access. A remote branch/PR cannot be published with the current repository access; no push or merge has been performed.
- Embeddings, Qdrant/SQLite, BM25/RRF/reranking, Gemini generation/refusal, JWT auth, `/ask`, `/subjects`, protected `/ingest`, working chat/upload UI, evaluation scripts/test set/results, analytics, and practice generation are not implemented yet.
- DOCX pagination is logical, not verified physical pagination. OCR can misread unit labels; unresolved headings stay unassigned rather than guessed. Complex PDF layouts and mixed text/image pages require source QA.
- Tests pass with upstream PyMuPDF SWIG and Starlette/httpx deprecation warnings. Python 3.11 and CI/Linux runs have not been verified in this session.
- Real-corpus evaluation and live Gemini verification require authorized team/faculty material and credentials. Synthetic tests do not establish answer quality.

## Next

- Publish the prepared foundation/ingestion PR once the repository account has write access; review and merge through the shared team workflow.
- Confirm our assigned module and use `docs/next-milestone.md` as the shared roadmap. Its next core target is cached Gemini/BGE embeddings, Qdrant indexing, and a basic `/ask` path with validated citations/refusal.
- Preserve the brief's checkpoint boundary: present the plan before implementing later milestones, and coordinate with teammates to avoid overlapping their assigned work.

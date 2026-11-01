# Project status

Last updated: 1 November 2026 (Asia/Kolkata).

## Initial inspection

- On 22 October, the local repository contained only `.git`, with no source files or commits to preserve. The initial local branch was `master`.
- On 24 October, the user supplied the shared GitHub repository. Its `main` then contained initial commit `e07b1f4` and an introductory README. That project description is preserved in the expanded README.
- On 1 November, refreshed `origin/main` at `ae18f3a`, which adds the team's CodeQL workflow. Our local feature branch now includes that shared history.
- `origin` now points to `https://github.com/dppandeydevesh/RAG-Based-Academic-Assistant-for-Indian-University-Syllabi.git`.
- The ingestion checkpoint was verified on Python 3.13.9 and Tesseract 5.5.1 on 23–24 October. The indexing feature below was implemented separately on 1 November; ingestion modules remain unchanged.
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
- Implemented Task 1 (cached embeddings, Qdrant vector store, SQLite manifests, local indexing CLI):
  - Typed `EmbeddingClient` and `VectorStore` interfaces in `backend/app/retrieval/base.py`.
  - Gemini embeddings (`gemini-embedding-001`, 768 dims) via REST API with 3 bounded retries and exponential backoff for HTTP 429/500/503 and timeouts; secret protection. Codex independently checked the current model identifier and corrected Antigravity's initial retired model default.
  - Optional local BGE embeddings (`BAAI/bge-small-en-v1.5`, 384 dims) via `sentence-transformers` with query instruction prefix.
  - Deterministic `FakeEmbeddingClient` for offline test suites.
  - Content-addressed disk cache (`data/cache/embeddings`) with atomic file writes and batching for cache misses.
  - Embedded local Qdrant persistence (`data/qdrant`) with RFC 4122 UUID5 chunk ID mapping, dimension verification, and metadata filtering.
  - SQLite document manifests (`data/metadata.sqlite3`) tracking index metadata and documents by stable `replacement_key = sha256(source_file, subject, doc_type, unit, year)`.
  - Idempotent indexing: unchanged files skip embedding generation and vector upsert (`status="unchanged"`).
  - Changed document replacement: journals obsolete chunk IDs in SQLite, removes them from Qdrant, and recovers interrupted cleanup before index, search, or status operations.
  - Local CLI (`academic-index` / `python -m app.retrieval.cli`) supporting `index`, `search`, and `status`.
  - Independent final `make test`: **86 passed**, 1 deselected. `make test-ocr`: **1 passed**. `make lint` and `git diff --check`: passed after Codex review fixes.
  - Synthetic end-to-end smoke check: indexed sample PDF (4 chunks), verified idempotent re-indexing skipped embedding calls, verified `--force` hit disk cache for all 4 vectors, verified filtered search by `--unit 1` returned exact matching chunks.
  - Task 1 implementation report written to `docs/antigravity-task-1-report.md`; it distinguishes Antigravity's implementation from Codex's review corrections.

## In progress

- Branch `codex/indexing-foundation` contains Antigravity's implementation and separate Codex review fixes. Task 1 is independently tested locally; no PR or publication has been performed.

## Blocked / not verified

- Rechecked GitHub access on 1 November: the connector reports `push=false`; local `gh` is signed in as `PrakharD2309` with `viewerPermission=READ`. Publication requires collaborator write access or authentication as an authorized account. No branch push, PR creation, or merge has been performed.
- BM25/RRF hybrid retrieval, cross-encoder reranking, Gemini generation/refusal, JWT auth, `/ask`, `/subjects`, protected `/ingest`, working chat/upload UI, evaluation scripts/test set/results, analytics, and practice generation are not implemented yet.
- DOCX pagination is logical, not verified physical pagination. OCR can misread unit labels; unresolved headings stay unassigned rather than guessed. Complex PDF layouts and mixed text/image pages require source QA.
- Recorded test runs passed with upstream PyMuPDF SWIG and Starlette/httpx deprecation warnings. Python 3.11 and CI/Linux/CodeQL runs have not been verified in this session.
- Real-corpus evaluation and live Gemini verification require authorized team/faculty material and credentials. Synthetic tests do not establish answer quality.
- Replacement identity uses a display filename plus subject, document type, unit, and year. Distinct source files sharing all these values still collide; keep filenames unique until ingestion carries a separate stable source key.

## Next

- Prepare Task 2 handoff for Antigravity: dense retrieval with subject/unit filters and structured generation/refusal, then independently review it.
- Task 1 independent review fixes are committed as `74c0f5c`. Task 2's bounded scope is recorded in `docs/antigravity-task-2.md`; implementation begins from that reviewed checkpoint.
- Keep each module explainable, independently reviewable, and accompanied by truthful handoff/test instructions. Keep the work local until publication is explicitly requested.

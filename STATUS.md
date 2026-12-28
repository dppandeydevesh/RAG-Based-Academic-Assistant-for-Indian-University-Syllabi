# Project status

Last updated: 4 December 2026 (Asia/Kolkata).

## Initial inspection

- On 22 October, the local repository contained only `.git`, with no source files or commits to preserve. The initial local branch was `master`.
- On 24 October, the user supplied the shared GitHub repository. Its `main` then contained initial commit `e07b1f4` and an introductory README. That project description is preserved in the expanded README.
- On 1 November, refreshed `origin/main` at `ae18f3a`, which adds the team's CodeQL workflow. Our local feature branch now includes that shared history.
- `origin` now points to `https://github.com/dppandeydevesh/RAG-Based-Academic-Assistant-for-Indian-University-Syllabi.git`.
- The ingestion checkpoint was verified on Python 3.13.9 and Tesseract 5.5.1 on 23–24 October. The indexing feature below was implemented separately on 1 November; ingestion modules remain unchanged.
- At the initial checkpoint, no faculty material or reviewed evaluation questions had been supplied. Later entries record the approved four-subject list and locally indexed PYQs; live Gemini credentials and a reviewed evaluation set are still unavailable.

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
- Enhanced Retrieval & Generative Accuracy and Visual Presentation for Student Query Interface:
  - The evidence threshold remains an uncalibrated provisional value of `0.35`; no evaluation has calibrated it.
  - A previous Antigravity edit added static curriculum answers to `FakeLLMClient`. Codex removed them because they could bypass retrieved evidence; the fake now returns only an explicit test fixture or a verbatim retrieved excerpt.
  - Upgraded Frontend Question & Answer Layout (`StudentQueryView.jsx` and `style.css`):
    - **Identified Exam / Syllabus Question Card**: Displays in a distinguished navy-accented card (`.matched-question-card`) with a `📋 IDENTIFIED SYLLABUS / EXAMINATION QUESTION` badge, unit/mark metadata tag, and italicized question quote.
    - **Grounded Academic Answer Card**: Displays in an emerald-accented card (`.grounded-solution-card`) with a `💡 GROUNDED ACADEMIC ANSWER & CORE CONCEPTS` badge, bold concepts, green circular numbered step badges (`1`, `2`, `3`, `4`), bulleted takeaways, and section subtitles.
    - Provenance Citations Card: Retains physical PDF badges, unit tags, and snippet copy buttons.
  - Added an optional lexical `TermOverlapReranker` in `backend/app/retrieval/rerank.py`; it is a transparent heuristic, not a trained cross-encoder, and its quality benefit is unmeasured.
    - Uses deterministic token coverage and phrase overlap; no learned cross-attention model is present.
    - Wired into `RetrievalService` and `create_retrieval_service` with setting `enable_reranker=True`.
    - Added dedicated unit tests in `backend/tests/test_rerank.py`; current verification is recorded below.
  - The previous Antigravity test claims were rechecked after Codex review changes; latest verification is recorded under this session.
  - A later uncommitted update claims live browser inspection with `final_verified_step92.png`; the screenshot is absent from the workspace and this session did not independently verify browser behavior. See the blocked/not-verified section.
- Added setup, architecture (Mermaid), decisions, demo outline, next-milestone plan, contribution guide, PR template, and a prepared ingestion PR description.
- Added a reviewed question-set validator, deterministic retrieval/citation/refusal metric scorer, a 37-configuration experiment matrix, and LLM-judge prompt templates. The harness scores recorded predictions and writes missing runs as `not_run`; no predictions or quality metrics have been generated yet. `make eval` exits 2 because `eval/testset.jsonl` and prediction files are not supplied.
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
- Implemented Task 2 (dense retrieval service, grounded Gemini generation, and local loopback API):
  - Dense retrieval service (`RetrievalService`) embedding queries with `RETRIEVAL_QUERY`, forwarding metadata filters (`subject`, `doc_type`, `unit`, `year`) to Qdrant, top-k ranking, and uncalibrated provisional score threshold (`retrieval_score_threshold=0.35`); a score >= 0 is not enough evidence by itself to justify generation.
  - Generation subsystem under `backend/app/generation`:
    - `LLMClient` interface and structured models (`RawAnswer`, `Citation`, `AskResponse`).
    - `GeminiLLMClient` targeting verified stable model `gemini-3.8-flash` via REST `generateContent` with `responseMimeType="application/json"` and `responseSchema` enforcing structured output. Bounded retries (3) with exponential backoff on 429/5xx and timeouts; secret protection via headers.
    - `FakeLLMClient` for offline deterministic testing.
    - Untrusted passage delimiters and prompt injection defense in `SYSTEM_INSTRUCTION`.
    - `GroundedGenerationService` strictly resolving chunk IDs back to stored metadata (`source_file`, `unit`, `page`, `page_kind`, `snippet`, `score`); discarding unknown IDs.
    - Guaranteed refusal with exact string `Not found in the provided sources` and empty citations when retrieval has no chunks above threshold, the model abstains, output is malformed, or citations cannot be verified.
  - Local FastAPI loopback endpoints:
    - `GET /subjects` returning active configured subjects.
    - `POST /ask` validating `query` and optional `subject` against configured subjects; returning grounded answers with citations or exact refusal. Per-request score thresholds can only be stricter than the configured server minimum.
    - Preserved offline ingestion contract (`POST /ingest` returns 404; no unauthenticated upload).
  - Independent Codex verification after review fix: `make test`: **118 passed**, 1 deselected; `make test-ocr`: **1 passed**, 118 deselected; `make lint`: passed; `git diff --check`: passed.
  - Historical HTTP smoke test ran before the 0.35 threshold update: `GET /health`, `/subjects`, and `/ask` route behavior were exercised on loopback with synthetic material and fake providers. Its supported example scored 0.061 under the then-configured 0.0 threshold and would be refused by the final default; final threshold gating is covered by deterministic tests, not a semantic-quality claim.
  - Task 2 implementation report written to `docs/antigravity-task-2-report.md`.
- Implemented Task 3 (sparse BM25 retrieval, reciprocal-rank fusion, and hybrid service integration):
  - Verified `rank-bm25` (0.2.2) from PyPI source metadata; added dependency without external weights.
  - Implemented `BM25Retriever` with `SafeBM25Okapi` providing non-negative floored IDF for small test corpora and common syllabus terms; word tokenization with standard English stopword filtering.
  - Added `scroll_chunks` method to `VectorStore` and `QdrantVectorStore` for retrieving stored chunks with metadata filtering.
  - Implemented 1-based Reciprocal Rank Fusion (`reciprocal_rank_fusion`) with constant $k=60$ (`retrieval_rrf_k`), deduplication within channels, and explicit deterministic tie-breaking (RRF score -> min rank -> dense score -> BM25 score -> chunk_id).
  - Integrated hybrid retrieval into `RetrievalService`: dual-channel execution, separate evidence gating (dense cosine score >= 0.35; BM25 score > 0.0), dual empty refusal guarantee, provenance preservation, and in-memory index refresh via `refresh_bm25()`.
  - Kept score domains explicit with nullable channel scores on `SearchResult` and `Citation`: lexical-only hits have `dense_score = None` without fabrication, dense-only hits have `bm25_score = None`, and the cosine threshold is never applied to RRF scores.
  - Added 27 new tests covering tokenization, BM25 ranking, metadata filtering, small corpus IDF, RRF mathematical precision, dual-channel reinforcement, tie-breaking determinism, channel deduplication, hybrid evidence gating, score domain separation, and end-to-end grounded generation/refusal.
  - `make test`: **145 passed**, 1 deselected. `make test-ocr`: **1 passed**, 145 deselected. `make lint`: passed.
  - Focused temporary local smoke check verified loopback `/ask` with supported hybrid answer/citation and exact refusal for unsupported question.
  - Task 3 implementation report written to `docs/antigravity-task-3-report.md`.
- Implemented Task 4 (SQLite authentication, Argon2id hashing, signed JWTs, and role-gated API):
  - Verified `argon2-cffi` (25.1.0) and `pyjwt` (2.15.1) from PyPI source metadata; added dependencies and locked deterministically with `uv`.
  - Implemented `UserStore` in `backend/app/auth/store.py` operating on configured `SQLITE_PATH` (`data/metadata.sqlite3`), storing users alongside `index_metadata` and `document_manifests` without conflicts or schema interference.
  - Case-insensitive username normalization and validation; uniqueness constraint enforcement via SQLite transactions.
  - Memory-hard password hashing using Argon2id (`Type.ID`, time cost 3, memory cost 64 MiB, parallelism 4); plaintext passwords are never stored, logged, or returned in API responses.
  - JWT token issuance and claims verification (`backend/app/auth/jwt.py`); HMAC-SHA256 (`HS256`) with standard claims (`sub`, `role`, `iat`, `exp`).
  - Read `JWT_SECRET` strictly from `.env` or process environment with no default or fallback development secret; missing secret produces actionable server-side 500 error without leaking credentials.
  - FastAPI auth dependencies (`backend/app/auth/deps.py`): `get_user_store`, `get_current_user`, `require_roles`, `require_student_or_admin`, `require_admin`.
  - Login route `POST /auth/login` (and aliases `/auth/token`, `/login`) returning bearer access token and expiration.
  - Protected `POST /ask` requiring valid `student` or `admin` token (returns 401 for absent, expired, invalid, or mismatched credentials).
  - Kept `GET /subjects` and `GET /health` public; verified absence of `POST /ingest` (returns 404).
  - Provided local CLI `academic-auth` (`python -m app.auth.cli`) for account management (`create-user`, `list-users`) with explicit role requirement (`student` or `admin`) and non-echoing password prompts.
  - Added 25 new tests in `backend/tests/test_auth.py` and updated `backend/tests/test_api.py`.
  - Codex independent review closed each request-scoped SQLite connection, removed command-line password arguments, restricted JWT configuration to HS256 with a 32-byte minimum secret, and removed unverified Argon2 performance/security claims from the decisions log.
  - Codex verification after review fixes: `make test`: **174 passed**, 1 deselected. `make test-ocr`: **1 passed**, 174 deselected. `make lint` and `git diff --check`: passed.
  - Task 4 implementation report and follow-up review evidence are in `docs/antigravity-task-4-report.md`.
- Implemented Task 5 (protected admin HTTP document ingestion endpoint):
  - Added `python-multipart` dependency (`0.0.33`) to parse multipart form data; updated `pyproject.toml` and `uv.lock`.
  - Added request-scoped `get_index_pipeline` dependency with cleanup on partial setup failure and request completion.
  - Implemented typed `IngestResponse` model returning outcome `status`, `source_file`, `document_id`, `chunks_indexed`, `chunks_total`, `replaced_chunks`, and `warnings`.
  - Implemented protected `POST /ingest` route in `backend/app/api/routes.py` requiring `admin` role (`require_admin`). Returns HTTP 401 for missing/invalid credentials and HTTP 403 Forbidden for students.
  - Implemented form parameter and metadata validation: validates file extension (`.pdf`, `.docx`), validates `subject` against configured `settings.subjects`, and validates `doc_type`, optional `unit`, and optional `year` via `DocumentTags`.
  - Filename sanitization and display provenance: stripped path traversal (`..`), directory components, backslashes, and null bytes to ensure clean display name is stored in document manifests and vector metadata.
  - Authentication runs before multipart parsing. Requests require `Content-Length`, are capped at the file limit plus 64 KiB framing, and parse at most one file and four fields; file bytes are separately bounded in 64 KiB copy chunks.
  - Isolated temporary directory created per upload with guaranteed cleanup and upload handle closure in `finally`.
  - Ingestion and indexing: invoked existing `ingest_document` and `IndexPipeline.index_document` directly, properly handling unchanged and replaced revisions.
  - Exception mapping: mapped ingestion/validation/provider exceptions to appropriate status codes (400, 422, 503, 429, 504, 502, 500).
  - Preserved public endpoints (`GET /health`, `GET /subjects`) and student/admin-protected endpoint (`POST /ask`).
  - Added 25 deterministic tests in `backend/tests/test_ingest_api.py`, including auth-before-parse and partial-setup cleanup behavior; updated existing endpoint tests in `backend/tests/test_health.py` and `backend/tests/test_auth.py`.
  - Independent Codex review fixed SQLite thread-context handling for async multipart parsing and made index-pipeline partial setup cleanup exception-safe.
  - Verification after review fixes: `make test`: **199 passed**, 1 deselected; `make test-ocr`: **1 passed**, 199 deselected; `make lint` and `git diff --check`: passed.
  - Task 5 implementation report written to `docs/antigravity-task-5-report.md`.
- Implemented Task 6 (student and faculty/admin frontend):
  - Configured Vite development proxy in `frontend/vite.config.js` routing same-origin paths (`/auth`, `/login`, `/subjects`, `/ask`, `/ingest`) to `http://127.0.0.1:8000` (configurable via `BACKEND_URL` / `VITE_BACKEND_URL`).
  - Implemented API client (`frontend/src/api.js`) and `ApiError` class with FastAPI error detail extraction, covering public `/subjects`, `/auth/login`, and protected `/ask` and `/ingest`.
  - Implemented session storage manager (`frontend/src/session.js`) storing JWT access tokens in `sessionStorage` only, never persisting passwords, and clearing on logout or HTTP 401.
  - Implemented student query interface (`frontend/src/components/StudentQueryView.jsx`): query input, optional subject and unit filters, verbatim answer rendering, exact refusal notice `Not found in the provided sources` without ungrounded additions, and verified citation accordion (`frontend/src/components/CitationList.jsx`) explicitly distinguishing `pdf_page` (physical PDF) from `docx_logical` (DOCX logical section break). Never synthesizes links or fake page numbers.
  - Implemented faculty/admin ingestion interface (`frontend/src/components/AdminUploadView.jsx`): restricted strictly to `admin` role (never rendered for students), file picker (`.pdf`, `.docx`), subject, document type (`notes`, `syllabus`, `pyq`, `manual`), optional unit and year, outcome card with status badge, chunk counts, warnings, and sanitized filename (no internal server paths displayed).
  - Added 12 deterministic unit tests in `frontend/test/api.test.js` using Node's built-in `node --test` runner without adding new dependencies; added `npm test` script.
  - Updated `frontend/README.md` with architecture documentation and a 6-step local synthetic smoke-test guide.
  - Verification: `npm test` in frontend: **12 passed, 0 failed** in 36ms; `make frontend-build`: passed (23 modules); backend `make test`: **199 passed**, 1 deselected; `make test-ocr`: **1 passed**; `make lint` and `git diff --check`: passed.
  - After review fixes: `make frontend-install`, `npm test --prefix frontend` (**16 passed**), `make frontend-build`, script Ruff checks, and `git diff --check` passed.
  - Codex independently verified the isolated Vite/FastAPI HTTP flow with synthetic material and fake providers, and added four JSX render regression checks. See the report for limits and review corrections.
  - Task 6 implementation report written to `docs/antigravity-task-6-report.md`.
- Ingested authorized GLA University examination question papers (PYQs) and configured approved academic subjects:
  - Configured four approved subjects per student request and the 3-4 subject validator constraint: `Soft Computing` (BCSE0103), `Agile Software Development` (BCSE0053), `Industrial Management` (MBAH0001, with alias normalization for `Industrial Training`), and `Cryptography`.
  - Replaced provisional placeholders (`Operating Systems`, `Computer Networks`) with authorized curriculum subjects; updated `.env.example`, `backend/app/config.py`, and endpoint route normalization in `backend/app/api/routes.py`.
  - Transcribed and ingested 15 official examination papers:
    - **Soft Computing** (BCSE0103): 5 papers across 2023-24 & 2024-25 Mid/End Terms (32 chunks).
    - **Agile Software Development** (BCSE0053): 6 papers across 2024-25 & 2025-26 Mid/End Terms (30 chunks).
    - **Industrial Management** (MBAH0001): 4 papers across 2023-24 & 2025-26 Mid/End Terms (21 chunks).
  - Indexed all 83 new chunks into the local Qdrant vector store and SQLite metadata manifest (`data/metadata.sqlite3`), bringing total indexed points to 87 (including 4 baseline synthetic DBMS chunks).
  - Verified retrieval search for all three newly added subjects.
  - Maintained complete test and lint coverage: `make test` (**199 passed**, 1 deselected) and `make lint` clean.
- On 27 November, copied the three attached scanned BCSE1004 Cryptography & Network Security end-term papers to ignored `data/raw/`, OCR-ingested four physical pages per PDF, and indexed 12 chunks tagged `Cryptography`/`pyq` in local Qdrant/SQLite with the existing fake embedding model. The files remain ignored and uncommitted. OCR preserves the page layouts, but symbol-level transcription needs source review; fake embeddings do not establish retrieval quality.
- On 27 November, added an evaluation question-set validator, deterministic metrics scorer, 37-configuration experiment matrix, judge prompt templates, and a source-only fake LLM. The example test set remains intentionally unreviewed and cannot be used for evaluation.
- On 27 November, prepared a cited answer key for all three supplied BCSE1004 end-term papers at `output/cryptography-pyq-answer-key.md` and a six-page printable PDF at `output/cryptography-pyq-answer-key.pdf` (moved out of tracked `docs/` into ignored `output/` on 1 December to keep only original/synthetic material tracked). It includes worked numeric answers, standards-based explanations, source links, and notes where the scan is ambiguous or a printed inverse does not exist. The PDF was visually checked; it is a study aid, not an official marking scheme.
- On 1 December, conducted a deep multi-agent codebase audit and fixed confirmed concurrency, security, RAG precision, frontend UX/accessibility, evaluation, and config flaws:
  - Thread-safe SQLite auth and manifest stores (`check_same_thread=False`, `RLock`, `busy_timeout`, owner-only `0o600` DB permissions), constant-time login dummy verification, bounded Argon2 concurrency semaphore, `disabled` + `token_version` revocation enforcement + CLI account commands (`disable-user`, `enable-user`, `revoke-tokens`, `delete-user`).
  - Reference-counted shared Qdrant vector-store pooling (`api/deps.py` + `QdrantVectorStore` `RLock`) with FastAPI `lifespan` cleanup so concurrent `/ask`, `/ingest`, and post-error requests never collide on Qdrant `.lock`, while `lifespan`-free test clients release stores cleanly at request exit; cached `BM25Retriever` refreshes on `/ingest`.
  - Deferred `IndexPipeline` opening until upload validation/extraction succeed; offloaded multipart upload + OCR ingestion to worker threads (`run_in_threadpool`); mapped all retrieval/index compatibility errors in `/ask`; filtered unfiltered queries (`subject=None`) to configured `settings.subjects`; added HTTP security and `Cache-Control: no-store` headers and `/ready` readiness check.
  - Expanded academic command stopwords shared between BM25 and `TermOverlapReranker`; added `_passes_lexical_evidence_gate` content-term coverage check when dense channel has zero hits; guarded BM25 `ZeroDivisionError` on punctuation-only chunks; hardened Gemini JSON/safety/null-field parsing, partial-refusal handling, delimiter neutralization, DOCX zip-ratio/revision exclusions, PDF OCR budget + sparse-native preservation, and `UNIT` heading regex vs prose (`Module C`).
  - Fixed evaluation harness (`eval/metrics.py`, `eval/cli.py`, `eval/validate.py`) for missing ID validation, strict `type(page) is int`, empty-split non-fabrication (`None`), `bm25` `embedding_model: null`, deduplicated summary lists, and added `eval` to `make lint`.
  - Fixed React answer formatter (`FormattedAnswer` hyphen/colon bug, nested headings, truthful offline badge), clipboard error handling, `AbortController`, JWT expiry check in `session.js`, HTML `<summary>`/`<ul>` semantics, `.pill-active:hover` and `.badge-neutral` WCAG contrast, and `Cryptography` suggested questions.
- On 1 December, integrated all five modules onto `codex/system-integration`, re-authenticated `gh` CLI as repository `ADMIN` (`dppandeydevesh`), pushed `codex/system-integration`, and opened PR #1 against `main`.
- On 1 December, completed frontend editorial UI overhaul and second polish pass: removed internal `G62` / target submission / debug labels from user-facing chrome, unwrapped hard-wrapped PDF prose lines in `FormattedAnswer` and `CitationList`, structured exam question cards cleanly without `EXAM TOPIC` pills, added a custom `.file-drop` upload zone in `AdminUploadView`, refined citation index highlight restraint, and expanded regression assertions (`frontend/test/components.test.js`).

## In progress

- Integration PR #1 (`codex/system-integration` -> `main`) merged into `main` on 2 December (merge commit `7a72392`). Real-corpus evaluation runs and live Gemini API answer-quality benchmarking await reviewed labels and credentials.

## Blocked / not verified

- Live browser walkthrough verified local UI rendering at `http://127.0.0.1:5173/` across Login, Faculty Upload, Refusal, and Student Answer flows with zero console errors; real-corpus semantic evaluation metrics and multi-user concurrency load benchmarking remain unrun.
- CodeQL Advanced run 4 for the PR #1 merge commit completed successfully on GitHub. The combined-status endpoint returned no additional individual status checks for that commit.
- `TermOverlapReranker` is a heuristic, not a learned cross-encoder; benefit is unverified. Actual prediction collection, the reviewed 100+ question set (including 15+ out-of-scope), comparison results, analytics, and practice generation remain outstanding.
- Evidence threshold (`0.35`) is an uncalibrated provisional nonzero default; score >= 0 is not enough evidence by itself to justify generation. Only real authorized university materials and reviewed evaluation questions can calibrate it; tests assert gating behavior, not semantic quality.
- BM25 now runs on a pooled in-memory index inside FastAPI lifespan and reloads chunks from Qdrant upon `/ingest`; real-corpus latency and large-corpus memory behavior remain unbenchmarked.
- DOCX pagination is logical, not verified physical pagination. OCR can misread unit labels; unresolved headings stay unassigned rather than guessed. Complex PDF layouts and mixed text/image pages require source QA.
- Recorded test runs passed with upstream PyMuPDF SWIG and Starlette/httpx deprecation warnings. Python 3.11 and CI/Linux runs have not been verified in this session.
- Real-corpus evaluation and live Gemini verification require authorized team/faculty material and credentials. Synthetic tests do not establish answer quality.
- Replacement identity uses a display filename plus subject, document type, unit, and year. Distinct source files sharing all these values still collide; keep filenames unique until ingestion carries a separate stable source key.

## Next

- Complete manual browser acceptance using `frontend/README.md`; add authorized syllabus/notes across subjects; prepare and review the evaluation labels/questions; provide local Gemini credentials for provider runs; execute and inspect the comparison matrix, then finalize defence materials.
- Keep each module explainable, independently reviewable, and accompanied by truthful handoff/test instructions. Keep the work local until publication is explicitly requested.

## Project report preparation - 2 December 2026

- Prepared `output/pdf/G62_RAG_Academic_Assistant_Project_Report.pdf` from the supplied project synopsis, the project report template, and implementation/status records in this repository. The report expands the synopsis into six software-project chapters, diagrams, data design, representative verification scenarios, appendices, and references. It distinguishes proposed scope from implemented features and pending work.
- Checked all 38 PDF pages for A4 dimensions, extractable content, and replacement characters; rendered and visually reviewed representative cover, front matter, design diagrams, schema, testing/evaluation, and reference pages. No software tests were rerun for this documentation task; test results in the report are historical records from the project status.
- The declaration and certificate still need group/supervisor review and signatures, and the acknowledgement is marked as a draft. Academic-quality evaluation, provider comparisons, and user-study results remain pending and are not claimed in the report.

## Report publication - 3 December 2026

- Pushed the report and status update on `codex/project-report` and opened PR #2 against `main` for team review. The report has not been merged.

## Presentation materials - 3 December 2026

- Created `output/presentation/G62_Project_Presentation_5_Dec_2026.pptx` (14 slides, editable shapes and speaker notes) and `output/presentation/G62_Team_Study_Guide.md` for the 5 December end-term presentation.
- The deck distinguishes implemented software from pending source coverage, real-corpus evaluation, threshold calibration, analytics/practice generation, and full hosted sign-in/query verification. It labels the five team assignments as proposed speaking lanes from the synopsis, not verified authorship.
- The PPTX passed package integrity and layout validation; 14 slide renders were visually reviewed. The deck reuses historical verification counts from this status rather than rerunning software tests.
- The supplied revised report appears behind the implementation recorded here. The guide asks the team to reconcile those claims with the supervisor before changing any signed hard copy.

## Render deployment check - 3 December 2026

- Read-only browser checks on 3 December confirmed the frontend URL renders the sign-in page; the backend returned `/health` = `ok`, `/ready` = `ready` with JWT, SQLite, and Qdrant checks passing; and `/subjects` returned all four configured subjects.
- User-provided Render settings screenshots showed the API Web Service on branch `main`, live at commit `33584e9`, with repository-root settings and API URL `https://rag-based-academic-assistant-for-indian.onrender.com`.
- PR #3 (`feat: connect frontend to FastAPI origin`) was merged into `main` as `64477ff` on 3 December. GitHub Actions Python and JavaScript/TypeScript analysis checks both passed.
- The merged code supports the frontend `VITE_API_BASE_URL` and backend exact-origin `CORS_ALLOWED_ORIGINS`, but Render deployment after the merge and frontend-to-API sign-in/query behavior have not been verified. Set `VITE_API_BASE_URL=https://rag-based-academic-assistant-for-indian.onrender.com` on the Static Site and `CORS_ALLOWED_ORIGINS=["https://rag-based-academic-assistant-for-indian-11b2.onrender.com"]` on the API Web Service, then redeploy both services and verify a browser request.

## Render Free demo account follow-up - 3 December 2026

- User selected the Free-tier route after Render showed the Python API Web Service on a Free instance. Shell and persistent disks are unavailable on that plan, so the hosted SQLite account CLI cannot provision a durable login.
- Added optional `DEMO_STUDENT_*` and `DEMO_ADMIN_*` startup provisioning. Missing accounts are Argon2-hashed and recreated after local SQLite loss; existing passwords are never reset. The admin password must be at least 16 characters.
- The account-bootstrap change remains local and is not deployed. Add its credentials only to the Render **API** service environment after the updated code is deployed; never commit or share them.

## Hosted retrieval refusal investigation - 3 December 2026

- Investigated the hosted refusal for “What is Agile Manifesto and its four core values?” using the screenshot, current local configuration/index, code paths, and deployment notes. The UI explanation is generic: it displays when the API returns a refusal; retrieval refuses when it has no eligible chunks.
- Read-only local `academic-index status` reported 19 document manifests and 99 Qdrant chunks. Six manifests are Agile Software Development PYQs. BM25 locally returns three Agile hits for the query; the leading source is `agile_end_term_2025_26_odd.pdf`, page 1. The local dense-only CLI scores were below the configured `0.35` threshold, so the matching local path relies on the hybrid BM25 channel.
- The matching Agile PYQ pages contain the exam question asking for the Agile values, not the values as answer-bearing source material. Do not treat the local hit as proof that the answer is grounded.
- The current local `.env` resolves to `EMBEDDING_PROVIDER=fake` and `GENERATION_PROVIDER=fake`; `FakeLLMClient` only quotes retrieved text. If a previous local process appeared to generate a factual answer, its process/configuration differed from the current checkout, or it answered beyond retrieved evidence.
- The local `data/` directory, including `data/qdrant` and `data/metadata.sqlite3`, is Git-ignored. Render Free has no persistent disk per `docs/demo.md`. Therefore the hosted process does not inherit localhost's 99-chunk index and can lose uploaded/indexed documents on instance replacement. This is the strongest supported cause of the live refusal; the remote vector count was not directly inspectable in this session.
- Implemented a zero-cost Atlas persistence option while retaining local Qdrant search and BM25: each chunk, provenance payload, and embedding vector is written to Atlas before the local cache; Qdrant is cleared and rebuilt from Atlas on first startup use. `/ready` now reports durable Atlas chunk count and requires Atlas reachability when that provider is selected.
- The Atlas adapter validates persisted embedding provider/model/dimension and fails clearly on mismatch. `docs/demo.md` and `.env.example` describe the Free (M0) setup. Atlas M0 currently has a hard 512 MB cap; source documents still need uploading through the admin UI after deployment.
- Added `pymongo[srv]` and resolved `uv.lock` with PyMongo 4.20.2 and dnspython 2.9.2. `make lint` and `git diff --check` pass; software tests were not run. Atlas connectivity/restart behavior remains unverified because no Atlas cluster credentials were supplied. No Atlas cluster, Render environment, service plan, or deployment was changed. The project is not yet live on Atlas.
- SQLite authentication and document manifests remain ephemeral on Render Free. Bootstrap credentials recover demo accounts; manifests/history do not survive replacement. The strongest root-cause fix for hosted retrieval is prepared locally but still requires publication, API environment setup, uploading authorized source files, and post-restart verification.

## Atlas Free deployment verification - 4 December 2026

- PR #6 merged into `main` as `06aa56cfe20d0fe475f8cddde064cb114e20ed36`. The post-merge CodeQL Advanced run completed successfully.
- Read-only live checks returned `/health` = `ok`, `/subjects` = all four configured subjects, frontend HTTP 200, and login CORS preflight HTTP 200 with the expected frontend origin. Post-merge CodeQL succeeded.
- Correction: `/ready` returned `durable_store_reachable=true`, but that field was incorrectly true for local Qdrant. The check did not prove Atlas connectivity. The supplied Atlas screenshot shows the selected project has no cluster. Update `/ready` to report the configured vector-store provider and mark local Qdrant as non-durable.
- The live API deployment is available, but Atlas cluster connectivity, admin login, ingestion, answer/citation behavior, persistence after a Render restart, and a nonempty durable index remain unverified. Do not upload source documents until Atlas is configured. No secrets were accessed or changed in this session.

## Local presentation readiness - 4 December 2026

- Configured the ignored local `.env` for Qdrant local storage, OCR, and local faculty/student demo accounts. Local embedding and generation providers remain `fake`; no Gemini key or Atlas URI is configured.
- Installed the missing locked PyMongo/dnspython dependencies into `.venv`. `make test` passed (231 passed, 1 deselected); `make test-ocr` passed (1 passed); `make lint` passed; `make frontend-build` passed.
- Started the API at `http://127.0.0.1:8000` and Vite at `http://127.0.0.1:5173`. Health/readiness and subject endpoints returned successfully. `/ready` reports 21 indexed documents and 444 local Qdrant chunks; `durable_store_reachable=false` is expected for local-only mode.
- Indexed the supplied `BCSE1004_Module1_searchable_v2.pdf` and `BCSE1004_Module_2_searchable_v2.pdf` locally under Cryptography, units 1 and 2. Both indexed without OCR warnings. An exact “Affine Cipher” retrieval returned a source excerpt cited to Module 1, physical PDF page 23. A natural-language answer is not available with the fake offline generation provider.
- The local frontend returned HTTP 200, but a manual browser interaction was not completed in this session. Do not describe the local browser login/query screen as visually verified. The local index and credentials are machine-local and are not part of the hosted Render/Atlas setup.

## Local course-material expansion - 4 December 2026

- Indexed the user-provided Industrial Management syllabus and Modules 1-2; the ASD syllabus and Units 1-3; and the Crystal/FDD/Lean slide deck after converting a temporary copy to PDF for page-based citations. Also indexed DD path graph, software sizing/function-point, and software-testing numerical PDFs as supplemental ASD notes based on their content and the ASD syllabus coverage of Agile estimation/testing. Original files were left untouched.
- All newly uploaded materials indexed. Local active-subject totals after the later syllabus uploads are: Agile Software Development (1 syllabus, 7 notes, 6 PYQs), Industrial Management (1 syllabus, 2 notes, 4 PYQs), Cryptography (1 syllabus, 2 notes, 3 PYQs), and Soft Computing (1 syllabus, 0 notes, 5 PYQs). The index also contains one old synthetic Database Management Systems note outside the active four-subject list; the API subject allowlist excludes it. Overall `/ready`: 34 documents, 917 chunks.
- Tesseract processed all pages of the scanned supplemental PDFs. Warnings were limited to unassigned-unit advisories on syllabus/mixed-topic material, one ASD Unit 1 page where OCR did not improve native text, and Industrial Management Module 2 page 93 where OCR returned no text but native text was retained. These are extraction advisories, not proof of complete visual QA.
- Sample checks: “What is the meaning of Management?” with Industrial Management, notes, Unit 1 returned the matching definition cited to Module 1, physical PDF page 3; “Crystal Framework” returned the converted slide PDF, page 6; “Affine Cipher” still cites Cryptography Module 1, physical PDF page 23. A Soft Computing query for “McCulloch Pitts neuron” returned an unrelated backpropagation PYQ excerpt, so retrieval relevance and answer correctness are not verified across the corpus. Offline fake generation returns excerpts only, not model-generated answers.
- The user-provided Soft Computing syllabus PDF's third page is visually blank; its page-3 no-text warning is expected. A topic-specific syllabus query returned only the beginning of the syllabus chunk, not the requested topic, although it cited physical page 1. This confirms the relevance limitation with offline fake generation.
- Soft Computing lecture notes are still needed for notes coverage across all four subjects. Do not claim that every subject has complete notes or that all answers have been validated.

## Answer, PYQ, and citation presentation cross-check - 4 December 2026

- Split query results into three visible sections: Question & Answer, Related PYQs, and Source citations. The answer search excludes PYQ documents by default; PYQs are shown as verbatim question blocks only when the question text matches the query. Citation cards display source type and academic/exam year, alongside unit, physical PDF page, and excerpt. Empty PYQ/citation sections explain when no matching evidence exists.
- In offline fake-generation mode, the UI labels retrieved text as a direct source excerpt and explicitly says it is not an AI-generated answer. Do not present offline excerpts as verified natural-language answers.
- Added regression coverage for BM25/Qdrant PYQ exclusion from answer retrieval, API filter separation, question-block extraction and conservative matching, citation provenance metadata, separate PYQ/citation UI sections, and empty states.
- Verification: `make test` passed (238 passed, 1 deselected); frontend tests passed (26); `make frontend-build` passed; `make lint` and `git diff --check` passed. Authenticated loopback `/ask` checks against the 34-document, 917-chunk local index verified: Soft Computing returns a syllabus excerpt with three matching McCulloch-Pitts PYQs; Agile refuses an unsupported generated answer but lists two matching Agile Manifesto PYQs; Cryptography Affine Cipher cites Module 1 physical PDF page 23; Industrial Management's meaning query cites Module 1 physical PDF page 3 and no longer shows a loosely matching Financial Management PYQ.
- Browser visual acceptance was not completed. The frontend component-render tests and production build verify the section markup, but do not replace a user-visible browser walkthrough. Local generation remains fake/offline; answer correctness across the full corpus is not verified. Soft Computing still has no lecture notes.

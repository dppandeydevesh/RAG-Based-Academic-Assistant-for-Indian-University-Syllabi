# Antigravity Task 5 Implementation Report: Protected Admin Document Ingestion API

Date: 1 November 2026
Branch: `codex/admin-ingest`
Baseline: `4f47bed`
Author: Antigravity
Review State: Ready for independent Codex review

---

## 1. Scope Implemented

In accordance with `docs/antigravity-task-5.md`, `AGENTS.md`, and `STATUS.md`:

1. **Dependency Addition & Lockfile (`pyproject.toml`, `uv.lock`)**:
   - Added `"python-multipart>=0.0.18,<0.1"` to `dependencies` in `pyproject.toml` to support FastAPI / Starlette `UploadFile` and `Form(...)` parsing.
   - Ran `uv sync`, deterministically resolving `python-multipart==0.0.33` in `uv.lock` without updating unrelated dependencies.

2. **Resource Lifecycle Dependency (`backend/app/api/deps.py`)**:
   - Implemented request-scoped generator dependency `get_index_pipeline(settings: Settings = Depends(get_settings))` yielding `IndexPipeline`.
   - Wrapped pipeline lifecycle in `try ... finally` guaranteeing that `manifest_store.close()`, `vector_store.close()`, and `embedding_client.close()` are called on request completion or failure, avoiding file descriptor and SQLite connection leaks.

3. **Response Model (`backend/app/api/models.py`)**:
   - Implemented typed `IngestResponse` model:
     - `status`: Indexing outcome (`"indexed"`, `"unchanged"`, or `"replaced"`).
     - `source_file`: Sanitized display filename.
     - `document_id`: Deterministic hash ID of the ingested document.
     - `chunks_indexed`: Number of new chunk vectors upserted into Qdrant.
     - `chunks_total`: Total active chunks associated with this document.
     - `replaced_chunks`: Number of obsolete chunks removed during replacement.
     - `warnings`: List of non-fatal warnings (e.g. DOCX logical pagination advisory).

4. **Protected Admin Upload Route (`backend/app/api/routes.py`)**:
   - Implemented `POST /ingest` accepting multipart form data: file, subject, doc_type, and optional unit/year.
   - **Role Protection**: Enforced with `require_admin`. The endpoint takes a raw `Request`, so authentication runs before multipart parsing. Missing or invalid tokens return HTTP 401; authenticated students return HTTP 403 Forbidden.
   - **Form & Metadata Validation**:
     - Subject must belong to configured `settings.subjects` (HTTP 400).
     - Validates `doc_type` (HTTP 400) and optional `unit`/`year` integers and ranges (HTTP 422).
     - Validates file extension against allowed formats: `.pdf` and `.docx` (HTTP 400).
   - **Filename Sanitization & Display Provenance**:
     - Extracts a basename, rejects backslashes and null bytes, and uses the sanitized name for provenance. Temporary filesystem paths are not returned.
     - Ensures display filename recorded in `doc.source_file`, document manifests, and vector chunk metadata matches the clean source name without leaking internal filesystem paths.
   - **Bounded Streaming Copy**:
     - Streams uploaded file content in 64 KiB chunks to a temporary file inside an isolated temporary directory (`tempfile.mkdtemp(prefix="academic_upload_")`).
     - Requires `Content-Length` after authorization and caps the total multipart request at the configured file size plus 64 KiB of framing; parsing is limited to one file and four fields.
     - Tracks uploaded file bytes against `settings.max_file_mb * 1024 * 1024`. If exceeded, terminates immediately with HTTP 413 `Content Too Large`.
     - Validates that written file size > 0; empty uploads are rejected with HTTP 400.
   - **Pipeline Execution**:
     - Calls existing `ingest_document(path=temp_path, tags=tags, settings=settings, use_cache=True, force=False)` directly.
     - Calls `index_pipeline.index_document(ingestion_result)` directly. Reuses unchanged documents and handles replacement of modified revisions.
   - **Error Mapping**:
     - `IngestionError` -> HTTP 400.
     - `ValidationError` and malformed optional integer fields -> HTTP 422.
     - `MissingApiKeyError` -> HTTP 503.
     - `RateLimitError` -> HTTP 429.
     - `EmbeddingTimeoutError` -> HTTP 504.
     - `EmbeddingProviderError` -> HTTP 502.
     - Unhandled exceptions -> HTTP 500.
   - **Guaranteed Cleanup**:
     - `tempfile` directory and contents removed via `shutil.rmtree(temp_dir, ignore_errors=True)` in `finally`.
     - `file.close()` called explicitly in `finally`.

5. **Route Contract Preservation**:
   - `GET /health` and `GET /subjects` remain public and unauthenticated.
   - `POST /ask` remains protected by `require_student_or_admin`.
   - Updated `backend/tests/test_health.py` and `backend/tests/test_auth.py` to assert that unauthenticated requests to `/ingest` return HTTP 401 (route exists and requires authentication) while non-existent routes (`/upload`, `/api/ingest`) return HTTP 404.

6. **Comprehensive Test Suite (`backend/tests/test_ingest_api.py`)**:
   - Added 25 deterministic unit and integration tests covering:
     - Admin PDF ingestion returning 200 with status `"indexed"`, chunks, and document ID.
     - Repeat identical upload returning status `"unchanged"` with 0 chunks indexed.
     - Content update replacing obsolete chunks with status `"replaced"`.
     - Admin DOCX ingestion returning logical-page warnings.
     - Role denial: student user receives HTTP 403 Forbidden.
     - Unauthenticated denial: missing token, invalid signature, and expired token return HTTP 401.
     - Authentication is checked before parsing malformed multipart bodies.
     - Metadata validation: unknown subject and invalid doc_type return HTTP 400; malformed or out-of-range unit/year values return HTTP 422.
     - Input validation: empty file returns 400; unsupported extensions (`.txt`, `.exe`) return 400.
     - Security: path traversal filename sanitization, Windows backslash rejection.
     - Size limits: file exceeding `max_file_mb` returns HTTP 413.
     - Malformed inputs: corrupted/truncated PDF returns HTTP 400.
     - Resource cleanup: verifies temp directory removal and partial index-pipeline setup cleanup.
     - Provider error mapping: verified 503 on missing API key, 429 on rate limit, 504 on timeout, 502 on upstream provider error.
     - Schema coexistence: verified user store, document manifests, and vector store operate side-by-side without interference.

---

## 2. Verification Commands and Actual Results

### A. Backend Unit & Integration Tests (`make test`)
Command:
```bash
make test
```
Result:
```
================ 199 passed, 1 deselected, 6 warnings in 2.83s =================
```
Includes 25 new deterministic admin-ingestion API tests plus all existing offline tests.

### B. Real OCR Integration Test (`make test-ocr`)
Command:
```bash
make test-ocr
```
Result:
```
================ 1 passed, 199 deselected, 6 warnings in 0.49s =================
```

### C. Linting & Formatting (`make lint`)
Command:
```bash
make lint
```
Result:
```
.venv/bin/ruff check backend data/sample
All checks passed!
.venv/bin/ruff format --check backend data/sample
70 files already formatted
```

### D. Git Diff Check (`git diff --check`)
Command:
```bash
git diff --check
```
Result: Clean after report formatting (no whitespace issues or merge conflict markers).

---

## 3. File Manifest

### Modified Files:
- `pyproject.toml`: Added `python-multipart>=0.0.18,<0.1` dependency.
- `uv.lock`: Resolved `python-multipart==0.0.33` locked package.
- `backend/app/api/deps.py`: Added `get_index_pipeline` dependency with partial-setup and request cleanup.
- `backend/app/api/models.py`: Added `IngestResponse` Pydantic model.
- `backend/app/api/routes.py`: Implemented protected `POST /ingest` endpoint with auth-before-parse ordering, request-size limits, validation, streaming bounded copy, temp cleanup, and error mapping.
- `backend/app/retrieval/manifest.py`: Allowed sequential cross-thread use of a request-confined SQLite connection between async parsing and worker contexts.
- `backend/tests/test_health.py`: Updated unauthenticated `/ingest` assertion from 404 to 401.
- `backend/tests/test_auth.py`: Updated unauthenticated `/ingest` assertion to 401 and confirmed absence of alternate upload routes (`/upload`, `/api/ingest`).
- `docs/decisions.md`: Documented Task 5 architectural and security decisions.
- `STATUS.md`: Updated project status, test counts, and progress tracking.

### New Files:
- `backend/tests/test_ingest_api.py`: 25 comprehensive tests for the admin upload endpoint.
- `docs/antigravity-task-5.md`: Task 5 prompt specification.
- `docs/antigravity-task-5-report.md`: This implementation report.

---

## 4. Key Architectural & Security Decisions

1. **HTTP 413 Status Code**: Used Starlette's `status.HTTP_413_CONTENT_TOO_LARGE` (value 413) instead of deprecated `HTTP_413_REQUEST_ENTITY_TOO_LARGE` to ensure compatibility and eliminate deprecation warnings.
2. **Display Provenance vs. Temp Directory**: The temporary file is written to `temp_dir / sanitized_filename`. When passed to `ingest_document`, `doc.source_file` is set to `temp_path.name`, preserving the clean sanitized source filename in SQLite document manifests and vector metadata without leaking internal temporary paths.
3. **Bounded Request and File Sizes**: Authorization runs before multipart parsing. The declared request length is capped to the file-size limit plus 64 KiB of framing, and file bytes are copied to disk in 64 KiB chunks with a second exact file-size check.
4. **Lifecycle Resource Cleanup**: FastAPI generator dependency `get_index_pipeline` yields the pipeline and closes initialized resources in `ExitStack`, including if later setup fails. Uploaded file handles and temporary directories are also closed and deleted in route-level `finally` blocks.

5. **Independent Review Corrections**: Codex moved multipart parsing after the admin dependency, added request `Content-Length` and parser field/file limits, and added a regression test proving malformed unauthenticated bodies return 401 before parsing. The manifest connection now permits sequential cross-thread use required by the async route, and `ExitStack` closes already-created resources if later pipeline setup fails.

---

## 5. Review Guidance for Codex

1. Verify `make test`, `make test-ocr`, and `make lint` on branch `codex/admin-ingest`.
2. Inspect `backend/app/api/routes.py` for:
   - Admin authorization enforcement (`require_admin`).
   - Filename sanitization and path traversal prevention.
   - Bounded streaming copy and 413 enforcement.
   - Resource cleanup in `finally` blocks.
   - Correct exception status mapping.
3. Inspect `backend/app/api/deps.py` for clean resource lifecycle management.
4. Verify that no secret, cache, database, or temporary file is committed.

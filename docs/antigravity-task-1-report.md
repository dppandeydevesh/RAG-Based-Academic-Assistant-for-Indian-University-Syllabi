# Antigravity Task 1 Implementation Report: Cached Embeddings & Persistent Indexing

Date: 1 November 2026
Branch: `codex/indexing-foundation`
Baseline: `3f13ce4`
Author: Antigravity
Codex review: Completed locally on 1 November 2026; see section 5 for corrections and independent verification.

### Local Conventional Commits
- `3fe60fd`: `feat(retrieval): implement typed embedding clients, persistent disk cache, and error paths`
- `f2a0310`: `feat(indexing): add Qdrant local store, SQLite manifests, and indexing pipeline`
- `8ad6b43`: `docs: record Task 1 decisions, update status, and add completion report`

---

## 1. Scope Implemented

In accordance with `docs/antigravity-handoff.md` (Task 1) and `AGENTS.md`:

1. **Typed Interfaces (`backend/app/retrieval/base.py`)**:
   - `EmbeddingTask` enum (`RETRIEVAL_DOCUMENT`, `RETRIEVAL_QUERY`).
   - `EmbeddingClient` ABC specifying `provider`, `model_name`, `dimension`, `embed_texts()`, and `embed_query()`.
   - `VectorStore` ABC specifying `upsert()`, `search()`, `delete_chunks()`, `get_chunks()`, `count()`, and `close()`.
   - `SearchResult` and `VectorFilter` typed models preserving chunk provenance (`source_file`, `page`, `page_kind`, `extraction`, `unit`, `topic`).

2. **Embedding Providers & Error Handling**:
   - **Gemini (`backend/app/retrieval/gemini.py`)**: REST API client calling `models/{model}:batchEmbedContents`. Configured with model `gemini-embedding-001` (dim 768). Task types mapped to `RETRIEVAL_DOCUMENT` and `RETRIEVAL_QUERY`. Implements bounded retries (3) with exponential backoff on transient errors (HTTP 429, 500, 502, 503, 504, connection/read timeouts). Raises actionable errors (`MissingApiKeyError`, `RateLimitError`, `EmbeddingTimeoutError`, `EmbeddingProviderError`). Header-based authentication (`x-goog-api-key`); never logs or formats secrets.
   - **BGE (`backend/app/retrieval/bge.py`)**: Optional local fallback via `sentence-transformers` for `BAAI/bge-small-en-v1.5` (dim 384). Applies BAAI query instruction prefix (`Represent this sentence for searching relevant passages: `) to queries; passages receive raw text. Dependency is lazy-loaded; raises clear actionable instructions (`uv sync --extra bge`) if optional package is absent.
   - **Fake (`backend/app/retrieval/fake.py`)**: Deterministic L2-normalized pseudo-embeddings for offline testing without credentials or network dependencies.
   - **Errors (`backend/app/retrieval/errors.py`)**: Clean hierarchy rooted at `RetrievalError`.

3. **Persistent Disk Cache & Batching (`backend/app/retrieval/cache.py`)**:
   - `EmbeddingCache`: Content-addressed disk cache under `data/cache/embeddings`. Key is SHA-256 over canonical JSON `(provider, model, task, dimension, text)`. Atomic file writes (`.tmp` + `replace`). Corrupt or mismatched dimension files are safely discarded and recomputed.
   - `CachedEmbeddingClient`: Wraps any `EmbeddingClient`, checks cache first, partitions cache misses into configurable batches (`embedding_batch_size`, default 32), and persists newly generated vectors.

4. **Local Qdrant Vector Store (`backend/app/retrieval/qdrant.py`)**:
   - Embedded local mode (`qdrant-client` path persistence at `data/qdrant`).
   - Maps 64-char SHA chunk IDs to deterministic RFC 4122 UUIDs (`uuid.uuid5(uuid.NAMESPACE_URL, "urn:academic-chunk:" + chunk_id)`).
   - Validates vector dimensions on opening existing collections, raising `IndexIncompatibilityError` on mismatch. SQLite also validates provider/model identity.
   - Stores full chunk payload and enables filtered similarity search across `subject`, `doc_type`, `unit`, `year`, and `source_file`.
   - Supports deletion of obsolete chunk IDs on document replacement.

5. **SQLite Manifests & Idempotent Indexing Pipeline (`backend/app/retrieval/manifest.py`, `backend/app/retrieval/indexer.py`)**:
   - SQLite store at `data/metadata.sqlite3` with WAL mode.
   - `index_metadata` verifies index compatibility across process restarts.
   - `document_manifests` tracks documents by logical replacement key `sha256(source_file, subject, doc_type, unit, year)` separately from `content_sha256`.
   - **Idempotent indexing**: Unchanged files (`content_sha256` and `document_id` match) skip embedding calls and vector upserts completely (`status="unchanged"`).
   - **Document replacement**: New vectors are inserted, SQLite journals obsolete chunk IDs as `cleanup_pending`, Qdrant removes the old chunks, then SQLite marks the manifest indexed. Index/search/status retries interrupted cleanup.
   - **Failure resilience**: A Qdrant upsert failure leaves the previous SQLite manifest untouched. A manifest write failure triggers best-effort rollback of newly added points.

6. **Local Indexing CLI (`backend/app/retrieval/cli.py`)**:
   - `python -m app.retrieval.cli index <path> [--force] [--no-cache]`
   - `python -m app.retrieval.cli search <query> [--subject ...] [--unit ...] [--doc-type ...] [--year ...] [--top-k ...]`
   - `python -m app.retrieval.cli status`
   - Configured in `pyproject.toml` as `academic-index`.
   - Makefile target `index-sample` added.

---

## 2. Verification Commands and Actual Results

### A. Backend Unit & Integration Tests (`make test`)
Command:
```bash
make test
```
Result:
```
================= 79 passed, 1 deselected, 6 warnings in 0.47s =================
```
All 52 existing ingestion tests pass unchanged. 27 new tests added covering:
- Deterministic cache key derivation, atomic write/read, corrupt file recovery, dimension mismatch eviction.
- Partial cache hit batching and call count assertions.
- Gemini missing key validation, mocked 200 responses, rate-limit retry exhaustion, transient 503 recovery, timeout handling, secret masking.
- BGE query prefixing vs document raw text, lazy dependency error handling.
- Qdrant local persistence, reopening verification, dimension incompatibility rejection.
- Metadata filter isolation (`subject`, `unit`, `doc_type`).
- Chunk deletion and retrieval.
- SQLite manifest compatibility checks.
- Unchanged document skipping (0 embedding calls, 0 Qdrant upserts).
- Changed document replacement and obsolete chunk removal.
- Failure simulation without manifest corruption.
- CLI index, search, filter, and status end-to-end execution.

### B. Real OCR Integration Test (`make test-ocr`)
Command:
```bash
make test-ocr
```
Result:
```
================= 1 passed, 79 deselected, 6 warnings in 0.47s =================
```

### C. Formatting & Linting (`make lint`)
Command:
```bash
make lint
```
Result:
```
.venv/bin/ruff check backend data/sample
All checks passed!
.venv/bin/ruff format --check backend data/sample
40 files already formatted
```

### D. End-to-End Local Synthetic Smoke Check
1. **Ingest sample document**:
   ```bash
   make ingest-sample
   ```
   Output:
   ```json
   {
     "source_file": "synthetic_dbms.pdf",
     "pages": 2,
     "chunks": 4,
     "cache_hit": false,
     "warnings": [],
     "output": "data/processed/sample.json"
   }
   ```

2. **Index with local offline embeddings**:
   ```bash
   EMBEDDING_PROVIDER=fake .venv/bin/python -m app.retrieval.cli index data/processed/sample.json
   ```
   Output:
   ```json
   {
     "status": "indexed",
     "source_file": "synthetic_dbms.pdf",
     "document_id": "b2c148392b26b33313e17b2d9ce72322a11aac20f45a886a075db6e8486a220f",
     "replacement_key": "1fbcb270bde3713cd00f8132b0a07127d07e14eb8e351183136164488dd3393e",
     "chunks_indexed": 4,
     "chunks_total": 4,
     "replaced_chunks": 0,
     "cache_hits": 0,
     "cache_misses": 4
   }
   ```

3. **Re-index unchanged document (idempotency verification)**:
   ```bash
   EMBEDDING_PROVIDER=fake .venv/bin/python -m app.retrieval.cli index data/processed/sample.json
   ```
   Output:
   ```json
   {
     "status": "unchanged",
     "source_file": "synthetic_dbms.pdf",
     "document_id": "b2c148392b26b33313e17b2d9ce72322a11aac20f45a886a075db6e8486a220f",
     "replacement_key": "1fbcb270bde3713cd00f8132b0a07127d07e14eb8e351183136164488dd3393e",
     "chunks_indexed": 0,
     "chunks_total": 4,
     "replaced_chunks": 0,
     "cache_hits": 0,
     "cache_misses": 0
   }
   ```
   Confirmed: Zero embedding requests and zero redundant vectors created.

4. **Force re-index (cache hit verification)**:
   ```bash
   EMBEDDING_PROVIDER=fake .venv/bin/python -m app.retrieval.cli index data/processed/sample.json --force
   ```
   Output:
   ```json
   {
     "status": "replaced",
     "source_file": "synthetic_dbms.pdf",
     "document_id": "b2c148392b26b33313e17b2d9ce72322a11aac20f45a886a075db6e8486a220f",
     "replacement_key": "1fbcb270bde3713cd00f8132b0a07127d07e14eb8e351183136164488dd3393e",
     "chunks_indexed": 4,
     "chunks_total": 4,
     "replaced_chunks": 0,
     "cache_hits": 4,
     "cache_misses": 0
   }
   ```
   Confirmed: All 4 vectors retrieved from disk cache without re-embedding.

5. **Index status check**:
   ```bash
   EMBEDDING_PROVIDER=fake .venv/bin/python -m app.retrieval.cli status
   ```
   Output:
   ```json
   {
     "embedding_provider": "fake",
     "qdrant_path": ".../data/qdrant",
     "sqlite_path": ".../data/metadata.sqlite3",
     "documents_indexed": 1,
     "sqlite_chunk_count": 4,
     "qdrant_point_count": 4,
     "manifests": [
       {
         "source_file": "synthetic_dbms.pdf",
         "subject": "Database Management Systems",
         "unit": null,
         "doc_type": "notes",
         "chunks": 4,
         "indexed_at": "..."
       }
     ]
   }
   ```

6. **Filtered dense search**:
   ```bash
   EMBEDDING_PROVIDER=fake .venv/bin/python -m app.retrieval.cli search "relational keys" --unit 1
   ```
   Output:
   ```json
   {
     "query": "relational keys",
     "total_matches": 2,
     "matches": [
       {
         "chunk_id": "a6eb870655a6550524075ddfc7e9e8550f298641fd554b97ce90278fb0ffb402",
         "score": 0.0612,
         "source_file": "synthetic_dbms.pdf",
         "subject": "Database Management Systems",
         "doc_type": "notes",
         "unit": 1,
         "page": 1,
         "page_kind": "pdf_page",
         "extraction": "native",
         "snippet": "UNIT I: Relational data\nTopic: Keys\nSYNTHETIC G62 SAMPLE - NOT AN OFFICIAL UNIVERSITY DOCUMENT\n\nIn the fictional CampusLab database, Student has the attributes\nstudent_id, name, and programme. Its primary key is student_id.\nEnrollment has student_id ..."
       },
       {
         "chunk_id": "1d60121005532dce3754c51c3f52ed490d84d067f56dad633cb845215785930e",
         "score": -0.0879,
         "source_file": "synthetic_dbms.pdf",
         "subject": "Database Management Systems",
         "doc_type": "notes",
         "unit": 1,
         "page": 1,
         "page_kind": "pdf_page",
         "extraction": "native",
         "snippet": "Topic: Sample exercise\nList the primary key of Student and the composite key of Enrollment.\nOnly the schema in this synthetic note is evidence for the exercise.\n\nSynthetic teaching fixture | Page 1"
       }
     ]
   }
   ```
   Confirmed: Exactly 2 chunks from Unit 1 returned with physical page 1 citations, exact snippets, and vector scores.

---

## 3. Changed and Added Files

- **Core Retrieval & Indexing Modules**:
  - `backend/app/retrieval/base.py`: EmbeddingClient and VectorStore interfaces, search results, and filters.
  - `backend/app/retrieval/errors.py`: Actionable exception classes.
  - `backend/app/retrieval/cache.py`: Disk embedding cache and batching client decorator.
  - `backend/app/retrieval/gemini.py`: Gemini REST batchEmbedContents client with backoff and secret protection.
  - `backend/app/retrieval/bge.py`: Local BGE embedding client with query prefixing.
  - `backend/app/retrieval/fake.py`: Deterministic pseudo-embedding client for offline verification.
  - `backend/app/retrieval/qdrant.py`: Qdrant local embedded vector store.
  - `backend/app/retrieval/manifest.py`: SQLite document manifest and index metadata store.
  - `backend/app/retrieval/indexer.py`: Idempotent indexing pipeline and document replacement logic.
  - `backend/app/retrieval/factory.py`: Configuration factory for retrieval components.
  - `backend/app/retrieval/cli.py`: Local CLI for index, search, and status.
  - `backend/app/retrieval/__init__.py`: Package exports.
- **Configuration & Dependencies**:
  - `backend/app/config.py`: Added embedding and indexing settings with path resolution.
  - `.env.example`: Documented embedding and Qdrant/SQLite settings.
  - `pyproject.toml`: Added `qdrant-client`, `httpx` to main dependencies; added `sentence-transformers` to optional extra `bge`; added `academic-index` script.
  - `uv.lock`: Locked updated dependencies.
  - `Makefile`: Added `index-sample` command.
- **Tests**:
  - `backend/tests/conftest.py`: Added fake embedding and ingestion result fixtures.
  - `backend/tests/test_embedding_cache.py`: Cache key, atomic persistence, corrupt recovery, batching tests.
  - `backend/tests/test_embedding_providers.py`: Gemini backoff/retry, BGE prefixes, missing credentials tests.
  - `backend/tests/test_vector_store.py`: Persistence, reopening, dimension verification, filter isolation tests.
  - `backend/tests/test_indexing_pipeline.py`: Manifest compatibility, unchanged skipping, replacement tests.
  - `backend/tests/test_retrieval_cli.py`: CLI end-to-end integration tests.
- **Documentation**:
  - `docs/decisions.md`: Recorded Task 1 technical decisions (UUID mapping, replacement keys, cache architecture).
  - `docs/antigravity-task-1-report.md`: This completion report.
  - `STATUS.md`: Updated project status.

---

## 4. Honest Disclosures and Limitations

1. **No Live Paid API Calls Claimed**: Provider tests use mocked `httpx` transports and deterministic pseudo-embeddings. No live paid Gemini API calls or GPU inference took place. Live Gemini usage requires a valid `GEMINI_API_KEY` in `.env`.
2. **Dense Vector Search Only**: BM25 keyword search, reciprocal rank fusion (RRF), and cross-encoder reranking are intentionally deferred to the next milestone as specified.
3. **No Generation or Auth**: LLM generation (`LLMClient`), citation verification, `/ask` HTTP endpoint, JWT authentication, and UI were not implemented in this task.
4. **Local Concurrency**: Local Qdrant embedded mode locks its data directory to a single owning process. Multi-process concurrent write access requires a standalone Qdrant instance or a backend write lock if exposed beyond local CLI.
5. **Awaiting Review**: Stopped at Task 1 boundary as instructed. No branch push or merge has been performed.

## 5. Independent review follow-up (Codex, 1 November 2026)

The initial Antigravity change used the retired `text-embedding-004` default. Codex checked Google's
current model and REST reference and corrected the configured/default model to `gemini-embedding-001`.
The Gemini provider test now checks the model path, task type, and requested output dimension. Google
lists `gemini-embedding-001` as the stable text embedding model and documents `batchEmbedContents`;
the implementation still has no live credential/API verification. CLI `search` and `status` now check
SQLite model compatibility before operating on an index, with a regression test for a changed model
that retains the same vector dimension.

Codex also added finite-value and dimension validation for returned embeddings, closed owned HTTP
clients, distinguished PYQs by year in their replacement key, and added a SQLite cleanup journal.
If deleting obsolete Qdrant points fails, the manifest stays `cleanup_pending`; a later index, search,
or status command retries the idempotent deletion before proceeding. If a manifest write fails after
upsert, indexing attempts to remove only newly added points. A separate stable key is still needed
for two distinct input files that share the same display filename and tags.

After these review fixes, Codex independently ran `make test` (86 passed, 1 deselected),
`make test-ocr` (1 passed), `make lint` (passed), and `git diff --check` (passed). No live provider
call or semantic retrieval evaluation has been performed.

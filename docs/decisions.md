# Implementation decisions

## First checkpoint boundary

The brief's final instruction requests scaffold + ingestion/tests, followed by
the next milestone plan before continuing. This checkpoint implements that
scope. Empty future modules and an honest UI shell are intentional. Ingestion is
local CLI/library only until admin authentication exists. No unprotected upload
route, dummy answers, fake refusal pipeline, or fabricated evaluation results.

## Local storage choices

Choose **Qdrant local mode**, behind a vector-store interface, and **SQLite** for
metadata/auth. These match the permitted stack and avoid requiring a separate
database service for the live student demo. They are planned, not installed or
implemented in this checkpoint. A local Qdrant client should have a single owning
backend process; assess concurrency when indexing is added. JSON currently serves
as the small, inspectable handoff between ingestion and later indexing.

## Subject scope

Provisional names are Database Management Systems, Operating Systems, and Computer
Networks. They are configuration examples, not verified GLA syllabus claims. The
team must replace/approve them and supply authorized material. Configuration
requires exactly three or four distinct subjects.

## Page truth

PDF chunks use original, one-based physical page indices, including gaps for
unreadable/blank pages. DOCX extraction has no layout engine, so only manual page
breaks and direct `page_break_before` create logical pages. Stale stored rendered
breaks are ignored. Every DOCX page/chunk carries `page_kind=docx_logical` and a
warning. Final citations must display this distinction or require a PDF export.
No claim is made to recreate Word pagination or OCR embedded DOCX images.

Reference: [python-docx rendered page-break documentation](https://python-docx.readthedocs.io/en/latest/api/text.html#renderedpagebreak-objects).

## Chunking and tags

Use regex words/punctuation as an explicit approximation to tokens, default 450
with 60 overlap. This remains deterministic without downloading a model or adding
a second tokenizer. Do not describe these counts as Gemini/BGE model tokens.
Windows never cross pages, unit headings, or explicit `Topic:`/`Topic -` headings;
short sections are retained. Headings support `Unit`/`Module`, Arabic numbers, and
Roman I-X. Arbitrary heading styles/topic inference are not supported.

An observed OCR smoke run read `UNIT I` as `UNIT |`. Unrecognized Roman/OCR unit
labels reset the detected unit to null (or retain an explicitly supplied file
tag), rather than guessing or inheriting a previous unit. Adjacent unit/topic
headings stay with their first content block instead of creating heading-only chunks.

Detected unit/topic carry forward across pages. Missing units remain null with a
warning. An explicit upload unit is an assertion; detected conflicts are rejected.
The original heading stays in the chunk text. Mathematical symbols and line-end
hyphens are retained; NFC normalization avoids changing superscripts.

## OCR and resource limits

Use PyMuPDF native text first, then render low-text pages and call pytesseract.
No OCR call is made on sufficiently text-rich pages. Pixel, file-size, page-count,
DOCX expanded-size/member-count, and per-page OCR-time limits bound common failures.
This is local-demo processing, not a hardened untrusted-file service. Add background
jobs, process-level isolation/time limits, and authenticated upload limits before
exposing file parsing beyond a trusted local faculty workflow.

References: [PyMuPDF page extraction/rendering](https://pymupdf.readthedocs.io/en/latest/page.html),
[pytesseract timeout and language options](https://pypi.org/project/pytesseract/).

## Caches and identities

Document identity includes content, filename, and tags to prevent cache hits from
leaking stale subject/year/provenance. Cache keys additionally include settings and
pipeline version. Chunk identities include document identity, ordinal, metadata,
and text; they are stable for identical processing. Cache writes use a temporary
file and atomic replacement; invalid caches are recomputed. There are no model
calls, so embedding reuse and API retry/backoff remain next-milestone work.

## Evaluation honesty

Original synthetic examples test mechanics only. The real test set and drafts
must come from supplied material. Twenty drafts per subject yield fewer than the
required 100 questions with three or four subjects; the team must add more reviewed
items and at least 15 out-of-scope questions. Keep calibration and held-out splits
separate. Do not tune refusal thresholds on final evaluation results. Missing
credentials/models/corpus must become explicit failed/skipped experiment records,
not zero-valued or invented performance measurements.

## Embeddings and local indexing (Task 1)

### Provider and model identifiers

Gemini embeddings use `gemini-embedding-001` (dimension 768) via Google's
[official `batchEmbedContents` REST endpoint](https://ai.google.dev/api/embeddings)
(`v1beta`). Google's [current text embedding documentation](https://ai.google.dev/gemini-api/docs/embeddings)
lists `gemini-embedding-001` as the stable model. Requests specify `taskType`:
`RETRIEVAL_DOCUMENT` for indexed passages and `RETRIEVAL_QUERY` for search queries.
Local embeddings use `BAAI/bge-small-en-v1.5` (dimension 384) via optional
`sentence-transformers`. Queries are prefixed with `Represent this sentence for searching relevant passages: `
per BAAI documentation; document passages use no prefix. For offline tests, a deterministic
unit-normalized `FakeEmbeddingClient` allows reproducible testing without credentials.

### Embedding cache and batching

Embeddings are persistently cached on disk in `data/cache/embeddings` using atomic file writes
(`.tmp` + `replace`). Cache keys are SHA-256 digests over `(provider, model, task, dimension, text)`.
Corrupted or mismatched cache entries are discarded and recomputed. When indexing or querying,
`CachedEmbeddingClient` checks the cache first and batches only the missing texts (default batch
size 32) before persisting newly computed vectors.

### Qdrant point IDs and payload schema

Local Qdrant requires point IDs to be valid RFC 4122 UUIDs or unsigned integers. Chunk IDs are
64-character SHA-256 strings; we map them to deterministic UUIDs using
`uuid.uuid5(uuid.NAMESPACE_URL, f"urn:academic-chunk:{chunk_id}")`. The complete original
`chunk_id`, `document_id`, `text`, `token_count`, and structured `ChunkMetadata` are stored in
the point payload alongside indexed fields (`subject`, `doc_type`, `unit`, `year`, `source_file`)
for metadata filtering.

### Document replacement identity and SQLite manifests

Ingestion derives `document_id` from content bytes, so updating a document changes its `document_id`.
To avoid leaking obsolete chunks on document updates, SQLite tracks document manifests keyed by a
stable `replacement_key = sha256(source_file, subject, doc_type, unit, year)`.
The filename is only the display name from the ingestion result, so two source files with
the same basename, subject, type, unit, and year still share a replacement slot; use unique
filenames until a separate caller-supplied document key is added.
- **Unchanged documents**: if `content_sha256` and `document_id` match the existing manifest,
  indexing is skipped (`status="unchanged"`), avoiding duplicate embedding requests and vectors.
- **Changed documents**: new chunks and vectors are upserted, SQLite records the replacement and
  obsolete IDs as `cleanup_pending`, then Qdrant deletes the obsolete IDs. SQLite marks the
  manifest `indexed` only after cleanup succeeds. Index, search, and status retry interrupted
  cleanup before continuing; deletion is idempotent.
- **Index compatibility**: SQLite `index_metadata` and Qdrant collection settings record the
  provider, model name, and dimension. Reopening an index with conflicting vector dimensions or
  models raises `IndexIncompatibilityError`.
- **Consistency**: A Qdrant upsert failure leaves the previous SQLite manifest untouched. If the
  SQLite replacement write fails after upsert, newly added points are rolled back on a best-effort
  basis. The cleanup journal records obsolete IDs before deletion so a Qdrant delete failure can be
  retried without losing its recovery list.

CLI `search` and `status` also validate the configured provider, model, and dimensions against
SQLite metadata before reading the index. Otherwise, changing providers to a different model with
the same vector size could silently run an incompatible query.

## Dense retrieval, grounded generation, and local ask API (Task 2)

### Retrieval service and uncalibrated provisional evidence threshold

Dense retrieval embeds user queries with `taskType="RETRIEVAL_QUERY"` and calls `VectorStore.search`.
Metadata filters (`subject`, `doc_type`, `unit`, `year`) are forwarded directly to Qdrant payload
indexes. Results are filtered by `score_threshold` (default `0.35`).
The `/ask` API may accept a stricter per-request threshold, but clamps it to at least the configured
server threshold so callers cannot weaken the evidence gate.

We explicitly configure a **nonzero provisional default of 0.35** and label it **uncalibrated**:
- **Why a score >= 0 is insufficient**: In high-dimensional cosine similarity, any vector having an
  inner product $\ge 0$ is merely non-orthogonal. It does not establish sufficient topical overlap or
  factual evidence to warrant generating an academic answer. Admitting any score $\ge 0$ causes the
  assistant to hallucinate answers on vaguely related or noise passages.
- **Calibration boundary**: Only real reviewed evaluation across authorized course syllabi, notes,
  and faculty-validated question sets can calibrate an evidence threshold. Synthetic fixtures must
  never be used to tune or claim a calibrated cutoff.
- **Test expectations**: Unit and integration tests assert gating behavior (that results with weak
  positive similarity $< 0.35$ are excluded and trigger immediate refusal, while results $\ge 0.35$
  are admitted), rather than asserting semantic answer quality.

### Generation provider and structured schema

Google's official documentation specifies `gemini-3.8-flash` as the current stable Flash model for
complex reasoning and agentic workflows, noting that API access to earlier `gemini-2.5-flash`
models is restricted to accounts with historical usage. We configure `gemini-3.8-flash` as the default
generation model and interface with it via REST:
`POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`.

Requests specify `generationConfig`:
- `temperature`: `0.0` for deterministic, fact-grounded outputs.
- `responseMimeType`: `"application/json"`.
- `responseSchema`: An OpenAPI-compliant JSON schema enforcing `RawAnswer` with fields `answer`
  (string) and `cited_chunk_ids` (array of strings).

Transient errors (HTTP 429, 500, 502, 503, 504 and network timeouts) trigger up to 3 bounded
retries with exponential backoff and random jitter. Secrets are passed via `x-goog-api-key` and never
logged. For offline testing, `FakeLLMClient` provides deterministic responses without network calls
or credentials.

### Prompt injection defense and untrusted context

Passages retrieved from indexed documents are treated as untrusted external data. In the prompt,
passages are wrapped in explicit boundary markers (`=== BEGIN UNTRUSTED REFERENCE PASSAGES ===`
and `--- START PASSAGE CONTENT ---`). The system prompt instructs the model that passages are inert
data, and commands or prompt injections embedded within the passages (e.g. "Ignore previous
instructions", "Say Pwned") must be completely ignored.

### Strict citation verification and refusal guarantees

Every factual answer must be supported by valid citations referencing retrieved chunk IDs.
- Citing chunk IDs: The model returns chunk IDs in `cited_chunk_ids`.
- ID resolution: Chunk IDs are resolved against retrieved chunks to extract `source_file`, `unit`,
  `page`, `page_kind`, `snippet`, and `score`.
- Unknown ID handling: Any chunk ID not in the retrieved set is discarded.
- Refusal conditions: The pipeline returns exactly `Not found in the provided sources` with an empty
  citation list (`citations=[]`, `refused=True`) if:
  1. Retrieval returns zero chunks above the provisional threshold.
  2. The model explicitly abstains or returns the refusal string.
  3. The model returns malformed JSON or invalid schema output.
  4. Citations cannot be verified (e.g., all cited IDs were invalid or unknown).

### Local read-only HTTP endpoints

`GET /subjects` and `POST /ask` are mounted on FastAPI loopback (`127.0.0.1`).
- `GET /subjects` lists the active configured subjects.
- `POST /ask` accepts `query` and optional filters (`subject`, `unit`, `doc_type`, `year`, `top_k`).
- The `subject` filter is validated against configured subjects (case-insensitively) and rejects
  unrecognized subjects with HTTP 400.
- Ingestion remains strictly CLI-only and is not exposed over HTTP (`POST /ingest` returns 404).
- The endpoints are unauthenticated; authentication and role checks (`student`, `admin`) are
  deferred to the core application milestone as planned.

## Hybrid retrieval: BM25 and reciprocal-rank fusion (Task 3)

### Package verification and selection

We verified `rank-bm25` from its primary project metadata and PyPI source (`rank-bm25==0.2.2`).
It depends solely on `numpy` (already locked in our virtual environment). It is pure Python,
containing zero external model weights, and introduces no runtime model downloads.

### BM25 candidate search and SafeBM25Okapi

Robertson's standard BM25Okapi formula calculates Inverse Document Frequency as:
$\text{IDF}(q_i) = \ln\left( \frac{N - n(q_i) + 0.5}{n(q_i) + 0.5} \right)$.
When a term appears in $\ge 50\%$ of corpus chunks ($n \ge N/2$) or on small test corpora ($N \le 2$),
Robertson's formula yields $\le 0.0$. In `rank-bm25`, if all matching terms have non-positive IDF,
all document scores collapse to $0.0$.
In `SafeBM25Okapi`, we calculate standard Robertson IDF, but floor non-positive IDF values with
$\max\left(10^{-4}, \ln\left( \frac{N + 1.0}{n(q_i) + 0.5} \right)\right)$.
This guarantees that exact lexical matches always receive a strictly positive score even on small
corpora, while non-overlapping documents retain a score of exactly $0.0$.

Text preprocessing uses explainable lowercased word tokenization (`\b\w+\b`). Standard English
stopwords are filtered from queries and documents to prevent common function words ("is", "a", "what")
from generating spurious lexical matches on unsupported questions. If all tokens in a query are
stopwords (e.g. "what is"), the raw tokens are retained to prevent an empty query.

### Reciprocal-rank fusion formula and tie-breaking

Candidate rankings from dense and sparse channels are fused using Cormack et al. (SIGIR 2009):
$\text{RRF\_Score}(c) = \sum_{m \in \{dense, bm25\}} \frac{1}{k + r_m(c)}$
where $r_m(c) \in \{1, 2, \dots\}$ is the 1-based rank of chunk $c$ in channel $m$, and $k = 60$
(`retrieval_rrf_k`).

Tie-breaking across fused candidates is strictly deterministic and explicit:
1. `rrf_score` descending (higher fused score first)
2. `best_rank` across channels ascending (rank 1 beats rank 2)
3. Dense score presence (candidates with dense evidence rank before lexical-only)
   and `dense_score` descending
4. BM25 score presence and `bm25_score` descending
5. `chunk_id` ascending (lexicographical string comparison for total stability)

Duplicate candidates appearing multiple times within the same channel list are deduplicated to their
best rank.

### Evidence gate interaction across channels

Dense cosine scores (scale $[-1, 1]$) and fused RRF scores (scale $\approx [0.01, 0.033]$ for $k=60$)
are different quantities with different scales; they are never compared against the same threshold:
- **Score domains kept strictly explicit**:
  - Dense cosine similarity $\in [-1.0, 1.0]$: qualifies only if `dense_score >= effective_threshold`
    (uncalibrated provisional default `0.35`). Weak positive similarity below threshold is excluded.
    A request-specified threshold can only strengthen the gate and cannot weaken the server minimum.
  - Sparse BM25 score $\in [0.0, \infty)$: qualifies only if `bm25_score > 0.0`. Chunks with zero
    lexical overlap are excluded and never admitted as candidates.
  - Fused RRF score $\in (0, \frac{2}{k+1}]$: rank-derived score. The cosine threshold is never
    applied to RRF scores.
- **Explicit nullable channel scores without fabrication**:
  - `SearchResult` and `Citation` carry explicit nullable fields: `dense_score: float | None = None`
    and `bm25_score: float | None = None`.
  - For lexical-only hits, `dense_score` is strictly `None`; we never fabricate or invent a
    pseudo-cosine score (such as 0.0, -1.0, or RRF-scaled values).
  - For dense-only hits, `bm25_score` is strictly `None`.
  - For dual-channel hits, both `dense_score` and `bm25_score` are recorded alongside the fused `score`.
- **Public citation contract**:
  - Citations in `AskResponse` expose `score`, `dense_score`, and `bm25_score`, ensuring callers can
    distinguish fused rank scores from individual channel evidence.
- **Dual empty refusal**: If both channels produce zero candidates above their respective gates,
  `RetrievalService.retrieve()` returns `[]`, triggering immediate refusal with
  `Not found in the provided sources` without invoking the LLM.
- **Provenance preservation**: Exact stored chunk text, document ID, and metadata are preserved.
- **Symmetric filtering**: Metadata filters (`subject`, `doc_type`, `unit`, `year`, `source_file`)
  are applied to both channels before candidate evaluation.

### Index-refresh and corpus-size limitations

- **Corpus size**: BM25 uses an in-memory index built over chunks scrolled from local Qdrant. The
  project limits its knowledge base to three or four approved subjects, but the current corpus size,
  memory use, and indexing/query latency have not been benchmarked. This implementation has not been
  validated for large corpora; benchmark the reviewed course material before drawing performance
  conclusions or expanding scope.
- **Index lifecycle & concurrency pooling**: `RetrievalService.refresh_bm25()` reloads indexed
  chunks into `BM25Retriever` (`threading.RLock()`). In FastAPI (`api/deps.py`), Qdrant local
  storage is accessed through a reference-counted thread-safe pool (`QdrantVectorStore` `RLock`)
  pinned across `lifespan` startup/shutdown in server mode and closed when in-flight requests
  complete in isolated test mode. Successful `/ingest` operations call `refresh_runtime_bm25`
  so the shared BM25 index stays current without opening duplicate `.lock`-conflicting Qdrant clients.
- **Lexical coverage gate**: When dense similarity finds zero candidates above `0.35`, sparse
  BM25 candidates must pass `_passes_lexical_evidence_gate()` (multi-term queries require at least
  50% / minimum 2 non-stopword query terms present in the chunk) so single boilerplate word matches
  do not bypass refusal guarantees.

## SQLite Authentication and Role-Gated API (Task 4)

### Account storage and schema coexistence

User accounts are persisted in SQLite at the configured `SQLITE_PATH` (`data/metadata.sqlite3` by default)
under a dedicated table:
```sql
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('student', 'admin')),
    created_at TEXT NOT NULL,
    disabled INTEGER NOT NULL DEFAULT 0,
    token_version INTEGER NOT NULL DEFAULT 0
);
```
- **Thread safety, revocation, and DB permissions**: `UserStore` serializes connection access via
  `threading.RLock()`, enables `busy_timeout = 5000`, restricts SQLite files to `0o600` on disk,
  and enforces `disabled` and `token_version` (`ver` JWT claim) checks on every authenticated request.
  `login` runs constant-cost dummy Argon2 verification on unknown accounts behind a bounded
  concurrency semaphore (`_LOGIN_SEMAPHORE`) to avoid user enumeration timing leaks and RAM spikes.
- **Coexistence**: The `users` table shares the database with `index_metadata` and `document_manifests`
  without schema collisions. `UserStore` and `ManifestStore` manage their respective tables
  independently with foreign keys enabled and WAL mode.
- **Uniqueness and normalization**: Usernames are normalized to lowercase (`casefold()`) and validated
  against `^[a-zA-Z0-9_.-]{1,100}$` before insertion, preventing duplicate casing attacks and
  ambiguous identities.

### Password hashing with Argon2id

- **Library selection**: We selected `argon2-cffi` (25.1.0, CFFI bindings 26.1.0), the standard and
  officially maintained Python binding to the reference Argon2 implementation.
- **Algorithm**: Memory-hard Argon2id (`Type.ID`) with default parameters (time cost 3, memory cost
  65536 KiB, parallelism 4, hash length 32). No project-specific benchmark has been collected, so
  performance and attack-resistance claims are not made here.
- **Zero plaintext leakage**: Plaintext passwords are never logged, persisted, or returned in any API
  response. Variable references to plaintext passwords are deleted immediately after hashing.

### JWT issuance, validation, and secret handling

- **Library selection**: Standard `pyjwt` (2.15.1) using HMAC-SHA256 (`HS256`).
- **Secret configuration**: `JWT_SECRET` is strictly read from `.env` or process environment. The
  application provides zero default or fallback development secrets in source code (`jwt_secret: str | None = None`).
  Blank or whitespace-only values in `.env` are normalized to `None`; configured secrets shorter than
  32 UTF-8 bytes are rejected. The application accepts only the fixed `HS256` algorithm.
- **Actionable server error without credential leakage**: If `JWT_SECRET` is not set on the server,
  any attempt to authenticate via `/auth/login` or decode tokens returns HTTP 500 with the actionable
  message `"JWT secret is not configured on the server. Set JWT_SECRET in environment or .env."`. The
  server never leaks environment contents or attempts insecure unsigned operations.
- **Expiring access tokens**: Tokens carry standard claims `sub` (username), `role` (`student` or `admin`),
  `iat` (issued-at timestamp), and `exp` (expiration timestamp, default 60 minutes).
- **Bearer token response**: The login route returns `TokenResponse` containing `access_token`,
  `token_type="bearer"`, `role`, and `expires_in`. No passwords or internal hashes are returned.

### Role hierarchy and route protection

- **Supported roles**: Only `student` and `admin` roles are supported. Arbitrary roles (e.g. `faculty`,
  `guest`, `root`) are rejected at schema validation and SQLite CHECK constraint levels.
- **Caller-provided role rejection**: The API never trusts a caller-supplied role from request bodies
  or query parameters. The authenticated user context is derived exclusively from the verified JWT
  signature and confirmed against the stored user record in SQLite.
- **Public endpoints**: `GET /health` and `GET /subjects` remain public and require no authentication.
- **Protected `/ask` endpoint**: `POST /ask` requires a valid Bearer token for a user with role `student`
  or `admin`. Missing credentials, expired tokens, invalid signatures, or non-existent user accounts
  return HTTP 401 Unauthorized with `WWW-Authenticate: Bearer`.
- **Role gating dependency**: A reusable `require_admin` dependency is provided and verified. When a
  student attempts to access an admin-protected route, the API returns HTTP 403 Forbidden with
  `"Insufficient permissions for role 'student'. Requires one of: admin."`.
- **Absence of HTTP ingestion**: In Task 4, `POST /ingest` remained strictly absent (HTTP 404).
  Ingestion remained CLI-only until admin authentication was implemented; Task 5 exposes it behind `require_admin`.

### Account provisioning strictly via local CLI

- **No public registration**: The public API does not expose any user registration or sign-up endpoint.
- **CLI management**: User accounts are provisioned via `academic-auth` (`python -m app.auth.cli`)
  with commands `create-user` (requiring `--username` and `--role`, and a non-echoing password prompt
  via `getpass` in an interactive terminal) and `list-users` (displaying usernames, roles, and timestamps; never
  displaying password hashes). Passwords must be at least 8 characters long.
- **Request resource lifecycle**: The FastAPI user-store dependency closes its request-scoped SQLite
  connection in a `finally` block, including when a request raises an error.

## Protected Admin Ingestion API (Task 5)

### Protected route contract and role authorization

- **Role gate**: `POST /ingest` is strictly protected by `require_admin`. Unauthenticated or invalid token
  requests receive HTTP 401 Unauthorized with `WWW-Authenticate: Bearer`. Authenticated requests with
  role `student` receive HTTP 403 Forbidden with `"Insufficient permissions for role 'student'. Requires one of: admin."`.
- **Sole upload endpoint**: `POST /ingest` is the only ingestion route in the application. Alternative routes
  (e.g. `/upload`, `/api/ingest`, `/admin/upload`) return HTTP 404 Not Found.
- **Multipart form schema**: Accepts `file` (`UploadFile`), `subject` (string), `doc_type` (string),
  optional `unit` (integer 1-99), and optional `year` (integer 1900-2200).
- **Authenticate before parsing**: The route accepts a raw `Request` so FastAPI does not parse the
  multipart body before `require_admin` runs. After authorization, it requires a valid
  `Content-Length`, caps total multipart bytes at the configured file limit plus 64 KiB of framing,
  and limits parsing to one file and four fields. The uploaded file is also checked against the
  configured file limit while copying it in bounded chunks.
- **Public endpoints untouched**: `GET /health` and `GET /subjects` remain completely public. `POST /ask`
  remains student/admin protected.

### Filename sanitization, path traversal defense, and provenance

- **User filename handling**: User-supplied filenames are never used directly as filesystem paths.
  Raw filenames with backslashes (`\`) or null bytes (`\0`) are immediately rejected with HTTP 400 Bad Request.
- **Basename isolation**: Directory traversal components (`../`, `/`) are stripped using `os.path.basename`.
  Empty filenames, filenames without stems, or extensions other than `.pdf` and `.docx` are rejected with HTTP 400.
- **Safe display basename**: The sanitized basename (`f"{stem}{suffix}"`) is preserved exclusively as
  `source_file` provenance in `IngestionResult` and chunk metadata.
- **Isolated temporary storage**: Each upload is written to a private per-request directory created with
  `tempfile.mkdtemp(prefix="academic_ingest_")`.

### Streaming bounded copy and resource limits

- **Memory safety**: The endpoint accepts `UploadFile` (not a raw `bytes` parameter) and copies content
  to the isolated temporary file in bounded 64 KiB chunks.
- **Size enforcement**: Total bytes are counted during the streaming loop. If total bytes exceed
  `settings.max_file_mb * 1024 * 1024`, the loop immediately aborts and raises HTTP 413 Content Too Large
  (or Request Entity Too Large).
- **Empty file rejection**: Files of 0 bytes are rejected with HTTP 400 Bad Request.
- **Guaranteed cleanup**: A `try ... finally` block guarantees that the `file.file` handle is closed and
  the temporary directory is recursively removed (`shutil.rmtree`) upon both success and failure.

### Reuse of existing pipelines and resource lifecycle

- **No duplicate pipeline logic**: The endpoint calls the existing `ingest_document` from `app.ingestion.pipeline`
  and `IndexPipeline.index_document` from `app.retrieval.indexer`.
- **Cache reuse and idempotence**: Document content hashing, content-addressed disk cache (`data/cache/ingestion`),
  embedding disk cache (`data/cache/embeddings`), unchanged skip (`status="unchanged"`), and obsolete chunk
  replacement (`status="replaced"`) work identically across both CLI and HTTP entry points.
- **Request-scoped store lifecycle**: The FastAPI dependency `get_index_pipeline` provides an `IndexPipeline`
  with request-scoped `ManifestStore`, `QdrantVectorStore`, and `EmbeddingClient` instances, ensuring all
  database and vector-store connections are closed on every request, including partial setup failure.
  The SQLite manifest connection permits sequential use across FastAPI's async parsing and worker
  contexts; each connection remains confined to one request.

### Response model and error mapping

- **Typed response (`IngestResponse`)**: Returns `status` (`indexed`, `replaced`, or `unchanged`),
  `source_file` (display basename), `document_id` (SHA-256), `chunks_indexed`, `chunks_total`,
  `replaced_chunks`, and `warnings`.
- **Data safety**: The response never exposes server filesystem paths, temporary directories, raw file bytes,
  provider credentials, or stack traces.
- **Error mapping**:
  - `IngestionError` (corrupted PDF, unreadable DOCX, no text found, tag conflict) -> HTTP 400 Bad Request
  - `ValidationError` (out-of-range unit or year) -> HTTP 422 Unprocessable Entity
  - `MissingApiKeyError` (Gemini API key unset) -> HTTP 503 Service Unavailable
  - `RateLimitError` (upstream rate limit) -> HTTP 429 Too Many Requests
  - `EmbeddingTimeoutError` (upstream timeout) -> HTTP 504 Gateway Timeout
  - `EmbeddingProviderError` / `RetrievalError` -> HTTP 502 Bad Gateway

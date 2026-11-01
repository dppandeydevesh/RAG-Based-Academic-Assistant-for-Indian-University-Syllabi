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

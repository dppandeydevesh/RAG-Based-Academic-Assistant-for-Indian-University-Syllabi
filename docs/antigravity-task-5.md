# Antigravity Task 5 — Admin-only document ingestion API

Implement this bounded task on the current local branch `codex/admin-ingest`,
based on Task 4 review commit `4f47bed` (or its descendant). Read `AGENTS.md`,
`STATUS.md`, `docs/decisions.md`, `docs/next-milestone.md`, and the current
ingestion/indexing/auth APIs before editing.

## Goal

Expose the already working ingestion and indexing pipelines through one protected
FastAPI endpoint. Only admins may upload. Preserve all current local CLI behavior,
source provenance, embedding caching, SQLite manifests, and Qdrant replacement
semantics. Keep the feature small enough to explain in a viva.

## Required behavior

- Add `POST /ingest` using multipart form fields: one `file`, `subject`, `doc_type`,
  optional `unit`, and optional `year`. Accept only PDF and DOCX.
- Require `require_admin`; missing/invalid credentials return 401 and student role
  returns 403. Keep `/subjects` public and `/ask` student/admin protected.
- Validate the subject against configured subjects and validate all tags using the
  existing `DocumentTags` model. Do not add public registration or any other
  upload route.
- Use `UploadFile`, not a `bytes` parameter. Enforce `MAX_FILE_MB` using a bounded
  copy/read loop. Reject empty, malformed, unsupported, overlong, or unsafe
  filenames with actionable 4xx responses. Never use a user filename as a path;
  create a private per-request temporary directory, preserve only a sanitized
  basename as `source_file` provenance, and always remove the temporary upload.
- Use the existing `ingest_document` and `IndexPipeline` with configured settings
  and factories. Do not duplicate parsing, chunking, embedding, cache, or manifest
  logic. Close upload handles and all request-scoped embedding/vector/manifest
  resources on success and failure. Use the existing cache and idempotent index
  replacement behavior.
- Return a typed response with status (`indexed`, `replaced`, or `unchanged`),
  safe display filename, document ID, chunks indexed/total, replaced chunk count,
  and ingestion warnings. Do not expose filesystem paths, provider credentials,
  stack traces, raw file bytes, or password/token data.
- Map malformed/invalid source documents to actionable 4xx responses; missing
  embedding credentials and provider errors to safe 5xx/429/504 responses as
  appropriate. Do not leak secrets or provider response bodies.
- Add the maintained `python-multipart` dependency required for FastAPI multipart
  form parsing, with a compatible bounded version range and locked `uv.lock`.
- Add deterministic offline tests using fake embedding/vector dependencies or
  dependency overrides. Cover admin success, idempotent repeat/replacement,
  student denial, missing/invalid token, invalid subject/type/name, empty and
  malformed files, oversize input, provider errors, temp-file cleanup, and prove
  `/ingest` remains the only ingestion route. Preserve schema coexistence.
- Update `docs/decisions.md`, this task report, and `STATUS.md` with observed
  behavior and exact check results. Never report a live provider call unless one
  was actually performed.

## Scope boundaries

Do not implement frontend changes, reranking, analytics, practice generation,
evaluation metrics, deployment, push, PR, or merge. Do not create real accounts,
commit secrets, raw documents, local databases, caches, indices, or generated
evaluation output. Keep the work local and stop for independent Codex review.

## Verification

Run `make test`, `make lint`, and `git diff --check`. Run `make test-ocr` if any
ingestion/OCR code was changed. Report exact results, branch and base commit, local
commit hashes, and any limitations. Keep the commit group reviewable and local.

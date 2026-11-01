# Antigravity implementation handoff

## Workflow agreed 1 November 2026

Antigravity implements bounded milestones locally. Codex reviews the resulting
diff, independently runs relevant checks, and reports defects before the next
milestone starts. Implementation reports are not independent verification.
Keep actual authorship and review records accurate. No push, PR, merge, or deploy
is authorized by this handoff. Do not access unrelated projects or credentials.

## Task 1: cached embeddings and persistent local indexing

Read `AGENTS.md`, `STATUS.md`, `docs/decisions.md`, and
`docs/next-milestone.md` first. Preserve the tested ingestion implementation.
The baseline is commit `3f13ce4`; use a new `codex/` feature branch from the current
checkout. Preserve any existing local changes. Do not reset or discard files.

Implement only:

1. Small, typed `EmbeddingClient` and `VectorStore` interfaces under
   `backend/app/retrieval`, with configurable Gemini embeddings and optional
   `BAAI/bge-small-en-v1.5` through sentence-transformers. Verify SDK APIs/model
   identifiers against official documentation. Keep heavyweight BGE dependencies
   optional. Apply the appropriate document/query task types or prefixes.
2. Batched embedding requests, persistent cache keyed by provider/model/task/
   dimensions/text (and any other output-affecting configuration), bounded
   retries/backoff for transient failures, and actionable missing-credential,
   timeout, rate-limit, and invalid-response errors. Never cache invalid results
   or log secrets. Mock providers in offline tests; no live paid calls required.
3. Qdrant local persistence behind the interface plus SQLite document manifests.
   Preserve chunk provenance. Define a stable document replacement identity
   separately from the content hash so changed files replace obsolete chunks.
   Unchanged indexing must avoid embedding requests and duplicate vectors.
   Validate embedding dimensions/model compatibility on reopening the index.
   Define consistency/recovery behavior for failures between SQLite and Qdrant.
4. A local indexing CLI using the existing ingestion results and shared config.
   Include filtered dense search sufficient to test the stored vectors. Keep
   ingestion/indexing off HTTP until admin authentication is implemented.
5. Tests for cache reuse/invalidation, batching, bounded retry/error paths,
   unchanged indexing, changed-document replacement, persistence/reopening,
   filter isolation, and failed indexing without silently losing valid data.
   Use deterministic fake embeddings for offline integration tests with actual
   temporary Qdrant/SQLite stores. These are not semantic-quality evaluations.

Allowed supporting changes: `.env.example`, settings, Python dependency lockfile,
Makefile commands, tests, ignore rules, and directly relevant documentation.
Document interfaces and assumptions in `docs/decisions.md`. Keep modules small
and explainable in a student viva. Do not implement generation, BM25/RRF,
authentication, frontend, analytics, or evaluation in this task.

## Completion report and review boundary

Run `make test`, `make lint`, and a local synthetic index/re-index/search smoke
check. Record exact commands, results, changed files, and limitations in
`docs/antigravity-task-1-report.md`; update `STATUS.md`. Never invent test results
or treat mocked provider calls as live verification. Small local conventional
commits are allowed; identify their hashes in the report. Stop after this task
and await review. Do not start later milestones or claim Codex has reviewed it.

Codex will inspect every changed file, check the contracts and failure paths,
rerun relevant tests independently, and request targeted corrections as needed.

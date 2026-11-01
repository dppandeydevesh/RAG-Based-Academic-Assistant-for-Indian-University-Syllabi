# Next milestone plan — present before implementation

The ingestion checkpoint ends here. This plan is the review boundary requested in
the brief; the items below are not implemented in this checkpoint.

The team is splitting implementation across contributors and reviewing/merging
GitHub PRs. On 1 November the user confirmed that we will implement all modules
locally, use Antigravity for bounded work with Codex review, and prepare role-based
handoffs for teammates. The checkout is connected to the shared
remote and based on its latest fetched `main`. Submit the foundation/ingestion PR
only when the user requests publication. The 25 October target below has elapsed;
as of 1 November this remains the next core milestone. The plan was presented
before continuing implementation.

## Next core milestone (original target: 25 October): indexing and a basic source-grounded ask path

1. Define small `EmbeddingClient`, `VectorStore`, and `LLMClient` interfaces. Verify
   the current Gemini SDK/model availability before choosing concrete model IDs.
2. Implement Gemini embeddings, batched requests, disk cache, backoff for retryable
   provider failures, clear missing-key errors, and BGE via an optional dependency.
   Version/cache by provider/model/task type/text; avoid re-embedding unchanged text.
3. Persist chunks in Qdrant local and document manifests in SQLite. Prove repeated
   indexing is idempotent and replacing a document removes obsolete chunks.
4. Add dense retrieval with subject/unit/year filters. Preserve exact source
   snippets and page kinds. Start a small source-labelled retrieval fixture.
5. Implement structured Gemini generation with validated cited chunk IDs, the exact
   refusal string, and a configurable evidence gate. Refuse when context is empty,
   insufficient, or returned citations cannot be verified.
6. Expose `POST /ask` and `GET /subjects` locally. Add tests for retrieval ordering,
   filters, supported citations, empty/irrelevant evidence, and provider failures.
   Do not enable public HTTP ingestion until admin auth is ready.

Acceptance: one authorized/synthetic document can be ingested and indexed, a
supported question returns an answer with a verifiable file/unit/page/snippet,
and an unsupported question returns the exact refusal. Re-indexing does not
duplicate chunks or make repeat embedding requests. Distinguish mocked contract
tests from an actual Gemini call in the status report.

## By 8 November: core application

Add BM25, reciprocal rank fusion, optional explainable rerank, and ranking tests.
Implement SQLite users, secure password hashing, JWT validation and student/admin
roles. Only then expose protected `POST /ingest`. Connect React chat, filters,
expandable source snippets, sign-in, and faculty upload/tagging with clear errors.

## By 18 November: evaluation first, then optional features

Implement test-set validation and material-grounded drafts (20 per subject for
human review); complete at least 100 reviewed questions including at least 15
out-of-scope items. Implement the documented judges, retrieval/citation/refusal
metrics, and all requested experiment configurations. `make eval` must regenerate
measured CSVs and summaries. Only after MUST acceptance add PYQ charts and grounded
practice/revision generation.

## By 25–30 November: reproducibility and defence

Finalize held-out experiments and failure analysis, prepare the local offline
fallback demo with clearly labelled source-extractive behavior, fix demo bugs,
and prepare setup, architecture figures, result tables, and viva/demo scripts.
Deployment is optional until authorized; local reproducibility comes first.

## Inputs the team should prepare

Choose the three or four subjects; supply authorized syllabus/notes/manual/PYQ
files with unit/year tags; provide Gemini credentials through local `.env` when
provider integration begins; and nominate reviewers for the question set. These
inputs are not blockers for completing the current synthetic ingestion checkpoint.

# Antigravity Task 2: dense retrieval and grounded ask

## Scope

Build the next local milestone on a new `codex/grounded-ask` branch from the current
`codex/indexing-foundation` HEAD. Read `AGENTS.md`, `STATUS.md`,
`docs/decisions.md`, `docs/next-milestone.md`, and the completed
`docs/antigravity-task-1-report.md`. Preserve all existing work. Codex has reviewed
Task 1 and added its fixes in commit `74c0f5c`.

Implement only dense retrieval, source-grounded generation, and local read-only
ask/subject endpoints needed to demonstrate them. Do not implement auth, HTTP
ingestion/upload, frontend, BM25/RRF, reranking, evaluation metrics, analytics, or
practice generation yet.

## Requirements

1. Add a small retrieval service that embeds a query using `RETRIEVAL_QUERY`, calls
   the existing `VectorStore.search`, and supports subject/unit/year/document-type
   filters, a configurable top-k, and an explicitly provisional score threshold.
   Preserve exact stored source text and page provenance. Never invent source
   snippets or repair citation metadata.
2. Define typed `LLMClient` and structured answer models under
   `backend/app/generation`. Verify the current Gemini generation model, JSON
   response configuration, and REST/SDK request shape against Google's official
   documentation before selecting defaults. Use existing timeout/retry/error
   conventions and never expose credentials. Mock network tests; no live calls.
3. Generate answers only from retrieved source chunks. Treat source contents as
   untrusted data and ignore instructions embedded inside them. Require structured
   citations containing retrieved chunk IDs. Resolve IDs back to stored metadata;
   discard any unknown ID. Return citations with file, unit, page, snippet, and
   page kind. If retrieval finds no evidence above the provisional threshold, the
   model abstains, output is malformed, or citations cannot be verified, return
   exactly `Not found in the provided sources` with an empty citation list.
4. Add local `POST /ask` and `GET /subjects` to FastAPI. Validate optional query
   filters against configured subjects. Keep ingestion off HTTP. The development
   server must stay loopback-only. Do not claim the local ask endpoint has
   authentication; auth is a later milestone.
5. Add offline deterministic tests for retrieval ordering/filter forwarding,
   threshold abstention, source citation mapping, invalid/unknown citations,
   malformed model responses, provider timeout/rate-limit errors, and API request
   validation. Keep tests distinct from semantic quality evaluation.
6. Update `.env.example`, settings, lockfile only if needed, `docs/decisions.md`,
   and `STATUS.md`. Keep defaults explainable and note the score threshold is
   provisional until real authorized material and reviewed questions are tested.

## Completion boundary

Run `make test`, `make lint`, and a temporary local HTTP smoke test with synthetic
indexed material and mocked generation. Record exact results and limitations in
`docs/antigravity-task-2-report.md`. Keep synthetic/demo behavior labelled. Make
focused conventional commits on the new branch, report their hashes, and stop for
Codex's independent review. No push, PR, merge, or deploy.

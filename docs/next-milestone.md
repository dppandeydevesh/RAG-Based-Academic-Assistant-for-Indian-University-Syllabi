# Remaining core milestones — plan presented 1 November 2026

This plan follows the completed and locally reviewed ingestion, indexing, hybrid
retrieval, grounded generation, and SQLite authentication milestones. The user
confirmed that all modules will be implemented locally with Antigravity handling
bounded tasks and Codex independently reviewing the result. Work remains on local
feature branches until publication is explicitly requested.

The 30 November 2026 deadline is fixed. Prioritize the MUST product path and
evaluation deliverables; do not start PYQ analytics or practice generation until
the required application flows and evaluation are implemented and verified.

## Task 5 — Admin-only document ingestion API

Implement `POST /ingest` only behind the existing `require_admin` dependency.
Accept a PDF or DOCX plus validated `DocumentTags`, enforce configured upload and
document limits while streaming, use a safe temporary path and the original
basename only as display provenance, then call the existing ingestion and indexing
pipelines. Do not introduce a second ingestion implementation or a separate
backend. Preserve exact page/unit/source provenance and reuse embedding cache and
idempotent replacement behavior.

Cover successful indexing and replacement, repeated upload, invalid tags/type,
malformed or empty documents, oversize uploads, missing provider credentials,
unauthenticated and student requests, and cleanup of temporary files and local
resources. Use fake providers for deterministic offline tests; do not claim live
Gemini behavior. Keep raw uploads, cache data, vectors, and databases ignored.

Acceptance: only an authenticated admin can upload; a student receives 403 and
missing/invalid authentication receives 401; valid content is indexed locally
with its submitted tags and verified provenance; invalid content fails with an
actionable response and does not leave a raw upload behind.

## Task 6 — Student chat and faculty upload frontend

Use the existing React/Vite scaffold and the one FastAPI backend. Add sign-in,
student chat with configured subject/unit filters, expandable source citations,
and an admin-only upload/tagging screen. Send the bearer token to protected routes,
handle expired/invalid credentials and API errors clearly, and keep credentials out
of source control. No separate Node API or unverified source links.

Acceptance: frontend production build succeeds; API contracts match the backend;
the main student and admin flows have a locally reproducible smoke test.

## Task 7 — Reranking and evaluation harness

Implement the planned explainable optional reranker and tests, then build the
evaluation structure: JSONL test-set template and validator, material-grounded
draft-question workflow for human review, documented LLM-as-judge prompts, metric
scripts, experiment configurations, CSV outputs, and summaries. Include the
required baseline, chunk-size, embedding, dense/BM25/hybrid, and reranker
comparisons. `make eval` must fail clearly until valid reviewed inputs and
credentials are available; never emit fabricated metrics. A real 100+ question
set, 15+ out-of-scope questions, reviewed drafts, and provider-based results remain
dependent on authorized source material and human review.

Acceptance: deterministic unit tests validate schema, retrieval/citation/refusal
metrics, experiment wiring, and result generation from fixtures; live evaluation
claims are reported only after actual runs on reviewed material.

## Task 8 — Reproducible demo and defence materials

Update setup (under ten commands), architecture/data-flow diagram, demo script,
offline fallback behavior, limitations, result tables, and viva notes based on
verified implementation. Run the full backend/frontend checks and local end-to-end
smoke tests. Deployment remains optional and requires separate authorization.

## Deferred until MUST acceptance

PYQ charts/analytics and grounded practice/revision generation are SHOULD features.
Hinglish support is COULD. Start these only after the application flows, evaluation
harness, and required human-reviewed evaluation are complete.

## Inputs still needed for final evidence

The team must choose three or four faculty-approved subjects, provide authorized
syllabus/notes/manual/PYQ files with tags, add Gemini credentials through local
`.env` if provider-backed evaluation is required, and nominate reviewers for the
draft and final question sets. Until then, report only synthetic/offline checks.

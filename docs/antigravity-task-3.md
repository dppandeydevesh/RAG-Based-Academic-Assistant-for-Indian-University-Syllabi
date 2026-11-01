# Antigravity Task 3: BM25 and reciprocal-rank fusion

## Starting point and scope

Work on branch `codex/hybrid-retrieval`, created from the locally reviewed Task 2
commit `0f2130e` on `codex/grounded-ask`. Read `AGENTS.md`, `STATUS.md`,
`docs/next-milestone.md`, `docs/decisions.md`, and `docs/antigravity-task-2-report.md`.
The user authorized us to build all project modules locally; use Antigravity for
this bounded implementation and stop for Codex's independent review.

Implement sparse BM25 retrieval and reciprocal-rank fusion with the existing dense
retriever. Do not implement reranking, auth/JWT, HTTP ingestion, frontend, evaluation
metrics, PYQ analytics, or practice generation in this task.

## Requirements

1. Verify the current `rank-bm25` package API and dependency metadata from its
   primary project/PyPI source before adding or selecting a version. Update
   `pyproject.toml` and `uv.lock` reproducibly; do not download model weights.
2. Implement a small, explainable BM25 candidate search for indexed chunks and
   reciprocal-rank fusion with dense candidates. Use 1-based ranks and the
   documented RRF formula; make the constant and tie-breaking behavior explicit.
3. Preserve the exact stored chunk text and all existing file, subject, type, unit,
   year, page, and page-kind provenance. Apply metadata filters to both retrieval
   channels. Keep the API answer/citation contract intact.
4. Preserve the configured evidence/refusal gate. Dense cosine scores and fused
   RRF scores are different quantities; do not compare them as if they shared a
   scale or let an API request weaken the configured minimum. Document how lexical
   evidence participates in the gate and ensure no-overlap/zero-score BM25 results
   do not become unsupported candidates. Tests must check mechanics, not claim
   semantic quality or calibrate the provisional `0.35` threshold.
5. Keep this feature local and deterministic. Add tests for BM25 ranking, metadata
   filters, RRF ordering/formula/tie stability, duplicate candidates, empty corpus,
   no lexical overlap, provenance preservation, and evidence-gate/refusal behavior.
   Mock providers; do not make live Gemini requests.
6. Keep public interfaces typed and documented. Preserve all existing tests and
   avoid changing auth or HTTP ingestion behavior.
7. Update `docs/decisions.md`, `STATUS.md`, and write
   `docs/antigravity-task-3-report.md` with scope, design, exact commands/results,
   limitations, and commit hashes. Be candid about any index-refresh or corpus-size
   limitations.

## Completion boundary

Run `make test`, `make lint`, `make test-ocr`, and a focused temporary local smoke
check if it can be done without persistent sample or user data. Verify
`git diff --check`, branch, commits, and clean working tree. Make focused local
conventional commits and stop for Codex's independent review. No push, PR, merge,
or deployment.

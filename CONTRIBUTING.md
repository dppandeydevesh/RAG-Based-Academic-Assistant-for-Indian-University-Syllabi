# Shared GitHub workflow

This project is developed collaboratively. Each contributor, including us, works
on a focused branch and opens a pull request. Teammates review the change, resolve
feedback/conflicts, and merge accepted work into the shared default branch.

## Module ownership and integration

The five module boundaries are listed in `AGENTS.md`. The user confirmed on
1 November that they are implementing all five modules locally with this assistant,
then distributing module handoffs to teammates for testing, understanding, and
later PR submission. Keep actual authorship and review history accurate. Individual
teammate handles have not been supplied, so do not invent assignments or reviews.

Treat `ingestion/models.py`, configuration, API schemas, dependencies/lockfiles,
root commands, and status as shared interfaces. Mention changes to them in the PR
and coordinate with the affected owner. Each PR should describe what another
module consumes and any change to that contract. Avoid unrelated formatting or
feature changes across module boundaries.

## Branch and PR sequence

1. Use the [shared repository](https://github.com/dppandeydevesh/RAG-Based-Academic-Assistant-for-Indian-University-Syllabi)
   and its `main` default branch. This checkout began empty and is now connected
   as `origin`. Fetch and inspect teammates' latest work before publishing.
   Reapply relevant local changes onto shared history when needed; never overwrite
   it or force-push to establish a scaffold.
2. Start a focused branch from the updated shared default branch. Use `codex/`
   for agent-created branches and clear module/feature names. Commit in small
   groups with conventional messages such as `feat(ingestion): ...` or `fix(api): ...`.
3. Run the checks relevant to the change. Record exact commands and results in
   the PR; distinguish local results, mocked tests, live provider calls, and
   GitHub Actions results. Do not mark absent CI as passing.
4. Push the feature branch and open a PR against the shared default branch when
   authorized. Use the PR template. Request review from a teammate responsible
   for the affected module; do not invent handles or send review requests to an
   unspecified person.
5. Address feedback with focused commits. After resolving conflicts, rerun affected
   checks and inspect the final combined diff before requesting another review.
6. When the team authorizes the merge, verify that the latest commit has the
   agreed review and checks, no unresolved blocking comments, and no conflicts.
   Use the repository's chosen merge method and sync the local default branch.

The author may perform an authorized merge after peer review; authorship is not a
substitute for review. This guide records the team's workflow. GitHub branch
protection, required checks, and required reviewers are not configured by this
local documentation. Agree on those settings with the repository maintainer.

## Checks available at this checkpoint

- Backend changes: `make test` and `make lint`.
- OCR/extraction changes: also `make test-ocr` with Tesseract installed.
- Frontend changes: `make frontend-install` and `make frontend-build`.
- Ingestion demo: `make ingest-sample`; inspect provenance and cache behavior.
- Later retrieval/generation changes must add ranking/refusal tests and the real
  evaluation harness. `make eval` intentionally fails today.

Do not commit `.env`, raw faculty material, generated samples, caches, local DBs,
indices, or unreviewed results. Update `STATUS.md` with what is verified, what is
still incomplete, and the next handoff. Keep human-reviewed evaluation material
and synthetic fixtures clearly distinguished.

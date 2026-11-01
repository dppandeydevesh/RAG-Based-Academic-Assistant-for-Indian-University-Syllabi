# Antigravity Task 4 — SQLite authentication and role-gated API

Implement this bounded task in the current workspace and branch. Read
`AGENTS.md`, `STATUS.md`, `docs/decisions.md`, `docs/next-milestone.md`, and the
relevant API/settings/tests first. Preserve the existing ingestion, indexing,
hybrid retrieval, and grounded generation behavior.

## Goal

Add local account storage and authentication for the academic API before any
HTTP ingestion endpoint is introduced. Keep the code small and explainable in a
student viva. Do not implement reranking, frontend work, file upload, or
`POST /ingest` in this task.

## Required behavior

- Store users in SQLite using the configured `SQLITE_PATH`, without changing or
  losing existing index metadata or document manifests.
- Support only the `student` and `admin` roles. Do not add public registration;
  create accounts through a local CLI with an explicit role. Never store or log
  plaintext passwords.
- Use a maintained password-hashing library with a memory-hard password hash
  (Argon2id preferred) and a maintained JWT library. Pin compatible dependency
  ranges and update `uv.lock` deterministically. Verify package APIs against
  primary documentation before use.
- Add login/token endpoint returning a signed, expiring JWT. Read its signing
  secret from `.env` only; have no built-in development/default secret. Missing
  secret must produce an actionable server-side configuration error without
  leaking it.
- Validate signature, expiry, subject, and role on every protected request.
  Return 401 for absent/invalid/expired credentials and 403 for insufficient
  role. Never trust a caller-provided role.
- Require a valid student or admin token for `POST /ask`; keep `GET /subjects`
  public. There is still no HTTP ingestion endpoint. Provide a role dependency
  that a later protected admin-only ingestion route can use.
- Use safe parameterized SQL, transactions, uniqueness constraints, and
  reasonable input validation. Do not place tokens/passwords in logs or
  responses beyond the bearer access token returned at login.
- Add deterministic tests for password storage/verification, duplicate users,
  role validation, successful login, wrong password, missing secret, invalid
  signature, expiry, missing token, role denial, public subjects, authenticated
  `/ask`, and absence of `/ingest`. Tests must not need network access.
- Keep `.env.example` as placeholders/comments only; do not add a usable secret.

## Scope and constraints

- Auth-related code belongs under `backend/app/api` (or a small
  `backend/app/auth` package), with configuration in `backend/app/config.py`.
- Preserve existing `SQLITE_PATH` manifest data and verify initialization works
  when both auth and indexing schemas share one database.
- No external service calls, deployment, push, PR, merge, or real user account
  creation. Do not generate or commit real secrets.
- Add public-function type hints/docstrings, decisions documentation, and a
  truthful implementation report with files changed and verification results.
- Update `STATUS.md` after implementation and stop for independent Codex review.

## Verification

Run `make test`, `make lint`, and `git diff --check`; report exact results.
Do not claim tests that were not run. Include the branch/base commit and list
local commits if any. Keep changes in a reviewable feature commit group on the
current `codex/` branch; leave the work local and stop for Codex review.

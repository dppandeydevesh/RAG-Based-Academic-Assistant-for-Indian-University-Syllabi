# Antigravity Task 6 — Student and Admin Frontend

## Goal

Replace the honest React/Vite placeholder with the first working frontend for the existing FastAPI API. Implement student sign-in and grounded chat, plus faculty/admin sign-in and document upload. Keep behavior explainable for a student viva and preserve the current backend contracts.

## Scope

- Work only in `frontend/`, frontend-specific setup/docs, and `STATUS.md`. Do not change backend APIs, auth, retrieval, or ingestion. If a backend contract is insufficient, stop and report the specific mismatch rather than silently changing shared contracts.
- Use React + Vite already in the repository. Keep FastAPI as the only application backend. No LangChain, no second backend, no secrets in browser storage or source control.
- Add a Vite development proxy for the existing same-origin API paths (`/auth`, `/login`, `/subjects`, `/ask`, `/ingest`) to `http://127.0.0.1:8000`; allow an environment override if practical. The browser app should use relative API paths by default.
- Keep JWT in `sessionStorage`, attach `Authorization: Bearer <token>` only to protected `/ask` and `/ingest` calls, and clear it on logout or HTTP 401. Do not persist passwords. Login uses `POST /auth/login` with `{username,password}`, which returns `{access_token, token_type, role, expires_in}`.
- Load configured subjects from public `GET /subjects` (`{subjects: string[]}`). Show clear loading and retryable error states.
- Student screen: query field, optional subject and unit filters, submit to protected `POST /ask` with `{query, subject?, unit?}`. Render the server's `answer` verbatim. Render the exact refusal `Not found in the provided sources` without adding unsourced advice. Display citations in expandable accessible sections using only server fields `source_file`, `unit`, `page`, `page_kind`, and `snippet`; distinguish `pdf_page` from `docx_logical`. Do not synthesize source links or page numbers.
- Admin-only screen: show only when the server-issued role is `admin`. Provide PDF/DOCX selection and fields for subject, `doc_type` (`syllabus`, `notes`, `pyq`, `manual`), optional unit and year. Submit multipart form data to protected `POST /ingest`. Show returned status, source file, chunk counts, and warnings; never display internal paths. A student must never see the upload form and a backend 403/401 must still be handled correctly.
- Use semantic labels, keyboard-accessible controls, responsive layout, pending/empty/error/success states, and plain language. Avoid external fonts/assets and avoid claiming production readiness.
- Add deterministic frontend tests for the API client using Node's built-in test runner (or existing tooling if already available), injecting `fetch` rather than requiring live credentials. Cover login, authorization headers, multipart upload, server error detail, and 401 handling. Keep new dependencies minimal and lockfile-consistent.
- Add a concise local smoke-test guide with exact setup steps: local fake providers, local admin/student account creation, backend/frontend launch, admin upload of generated synthetic PDF, student question, visible citations, logout/401 behavior. Mark it as synthetic/local smoke evidence, not semantic evaluation.
- Update `frontend/README.md`, `STATUS.md`, and add `docs/antigravity-task-6-report.md` with files, decisions, and actual checks.

## Verification

- `make frontend-install`
- `npm test` (or the documented frontend test script)
- `make frontend-build`
- `git diff --check`
- Confirm no `.env`, token, credential, database, Qdrant files, cache, `node_modules`, or `dist` artifacts are staged.

## Git workflow

- Current branch must be `codex/frontend` based on Task 5 review commit `4f3a6a2`.
- Keep work local. Make focused conventional commits. Do not push, open a PR, merge, deploy, or begin Task 7.
- Stop after implementation, documentation, checks, and local commits for independent Codex review.

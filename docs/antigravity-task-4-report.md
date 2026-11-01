# Antigravity Task 4 Implementation Report: SQLite Authentication & Role-Gated API

Date: 1 November 2026
Branch: `codex/sqlite-auth`
Baseline: `25ea0f1` (Task 3 hybrid retrieval baseline on `codex/sqlite-auth`)
Author: Antigravity
Review State: Codex reviewed; follow-up fixes are committed locally

---

## 1. Scope Implemented

In accordance with `docs/antigravity-task-4.md`, `AGENTS.md`, and `STATUS.md`:

1. **Package Verification and Lockfile (`pyproject.toml`, `uv.lock`)**:
   - Selected `argon2-cffi` (`>=23.1.0,<26`) for memory-hard Argon2id password hashing and `pyjwt` (`>=2.8.0,<3`) for HMAC-SHA256 JWT operations.
   - Updated `pyproject.toml` dependencies and resolved lockfile deterministically using `uv sync`.
   - Added console script entry point `academic-auth = "app.auth.cli:main"`.

2. **SQLite User Persistence & Schema Coexistence (`backend/app/auth/store.py`)**:
   - Implemented `UserStore` operating on the configured `SQLITE_PATH` (`data/metadata.sqlite3` by default).
   - Created table schema:
     ```sql
     CREATE TABLE IF NOT EXISTS users (
         username TEXT PRIMARY KEY,
         password_hash TEXT NOT NULL,
         role TEXT NOT NULL CHECK(role IN ('student', 'admin')),
         created_at TEXT NOT NULL
     );
     ```
   - Verified that `users` coexists with `index_metadata` and `document_manifests` without conflicts or schema interference.
   - Normalized usernames to lowercase (`casefold()`) and validated format against `^[a-zA-Z0-9_.-]{1,100}$`.
   - Enforced uniqueness constraints with parameterized SQL transactions (`with conn:`).

3. **Memory-Hard Password Hashing (`backend/app/auth/hasher.py`)**:
   - Wrapped `argon2.PasswordHasher` providing default Argon2id (`Type.ID`, time cost 3, memory cost 64 MiB, parallelism 4, hash length 32).
   - Functions `hash_password(password)` and `verify_password(password, hashed_password)`.
   - Never logs, persists, or returns plaintext passwords.

4. **JWT Issuance and Verification (`backend/app/auth/jwt.py`, `backend/app/config.py`, `.env.example`)**:
   - Added `jwt_secret: str | None = None`, `jwt_algorithm: str = "HS256"`, and `jwt_expire_minutes: int = 60` to `Settings`.
   - Secret key is read strictly from `.env` or process environment with zero fallback or compiled development secrets. Whitespace or empty values normalize to `None`.
   - Missing secret raises `MissingJwtSecretError` resulting in an actionable HTTP 500 error (`"JWT secret is not configured on the server. Set JWT_SECRET in environment or .env."`) without leaking secret contents.
   - Issued tokens carry claims `sub` (username), `role` (`student` or `admin`), `iat` (issued-at), and `exp` (expiration).
   - Decoding strictly verifies signature, expiration (`ExpiredTokenError`), and payload structure (`InvalidTokenError`).

5. **FastAPI Auth Dependencies & Role Enforcement (`backend/app/auth/deps.py`)**:
   - `get_user_store`: Provides `UserStore` instance for dependency injection.
   - `get_current_user`: Extracts Bearer token from `Authorization` header, decodes JWT, verifies user exists in SQLite, checks that token role claim matches the database record, and returns `AuthenticatedUser(username, role)`.
   - `require_roles(*allowed_roles)`: Dependency factory enforcing role authorization. Returns HTTP 403 Forbidden with actionable details when a user's role is insufficient.
   - Convenience dependencies: `require_student_or_admin` and `require_admin` (reserved for future protected ingestion route).

6. **FastAPI Route Protection (`backend/app/api/routes.py`)**:
   - Added `POST /auth/login` (with aliases `POST /auth/token` and `POST /login`) accepting `LoginRequest(username, password)` and returning `TokenResponse(access_token, token_type="bearer", role, expires_in)`. Returns HTTP 401 for wrong password or unknown user.
   - Protected `POST /ask` with `require_student_or_admin`. Rejects unauthenticated requests with HTTP 401.
   - Kept `GET /subjects` and `GET /health` public without requiring authentication.
   - `POST /ingest` remains absent (HTTP 404).

7. **Local User Management CLI (`backend/app/auth/cli.py`)**:
   - CLI commands:
     - `academic-auth create-user --username <username> --role <student|admin>`
     - `academic-auth list-users`
   - Passwords are entered only through the non-echoing `getpass` prompt; command-line password arguments are not accepted. Minimum 8 characters.
   - Never prints or logs passwords or password hashes.

---

## 2. Verification Commands and Actual Results

### A. Backend Unit & Integration Tests (`make test`)
Command:
```bash
make test
```
Result:
```
================ 171 passed, 1 deselected, 6 warnings in 1.22s =================
```
Includes:
- 25 dedicated auth tests covering hashing, verification, user store, duplicates, role constraints, JWT decoding, signature tampering, token expiration, missing secret, login route, protected `/ask`, role denial, public `/subjects`, and SQLite schema coexistence.
- 13 API tests covering `/subjects`, authenticated `/ask`, unauthenticated 401 refusal, query validation, and error propagation.

### B. Real OCR Integration Tests (`make test-ocr`)
Command:
```bash
make test-ocr
```
Result:
```
================ 1 passed, 171 deselected, 6 warnings in 0.42s =================
```

### C. Linting & Formatting (`make lint`)
Command:
```bash
make lint
```
Result:
```
.venv/bin/ruff check backend data/sample
All checks passed!
.venv/bin/ruff format --check backend data/sample
69 files already formatted
```

### D. Git Diff Check (`git diff --check`)
Command:
```bash
git diff --check
```
Result: Clean (zero trailing whitespace, zero conflict markers).

---

## 3. Files Created and Modified

| File | Status | Description |
|---|---|---|
| `pyproject.toml` | Modified | Added `argon2-cffi`, `pyjwt`, and script entry point `academic-auth` |
| `uv.lock` | Modified | Locked dependency metadata for `argon2-cffi`, `pyjwt`, and transitive dependencies |
| `.env.example` | Modified | Added commented placeholders for `JWT_SECRET`, `JWT_ALGORITHM`, `JWT_EXPIRE_MINUTES` |
| `backend/app/config.py` | Modified | Added `jwt_secret`, `jwt_algorithm`, `jwt_expire_minutes`, `validate_jwt_secret`, and `get_settings()` |
| `backend/app/auth/__init__.py` | Created | Package exports for models, store, hasher, JWT, and auth dependencies |
| `backend/app/auth/models.py` | Created | Pydantic models: `UserRole`, `StoredUser`, `AuthenticatedUser`, `TokenPayload`, `LoginRequest`, `TokenResponse` |
| `backend/app/auth/errors.py` | Created | Exception hierarchy for auth, validation, and role errors |
| `backend/app/auth/hasher.py` | Created | Argon2id memory-hard password hashing and verification |
| `backend/app/auth/store.py` | Created | SQLite user persistence, case-insensitive normalization, and transactions |
| `backend/app/auth/jwt.py` | Created | JWT access token issuance and claims verification |
| `backend/app/auth/deps.py` | Created | FastAPI dependencies `get_user_store`, `get_current_user`, `require_roles`, `require_student_or_admin`, `require_admin` |
| `backend/app/auth/cli.py` | Created | Local user management CLI (`academic-auth` / `python -m app.auth.cli`) |
| `backend/app/api/deps.py` | Modified | Re-exported `get_settings` from `app.config` to maintain clean dependency DAG |
| `backend/app/api/routes.py` | Modified | Added `/auth/login`, `/auth/token`, `/login`; protected `POST /ask` with `require_student_or_admin` |
| `backend/tests/test_api.py` | Modified | Added authenticated test context fixture and verified unauthenticated 401 rejection |
| `backend/tests/test_auth.py` | Created | 25 deterministic unit and integration tests for SQLite auth and role gating |
| `docs/decisions.md` | Modified | Documented Task 4 architecture decisions |
| `docs/antigravity-task-4-report.md` | Created | This report |
| `STATUS.md` | Modified | Updated project status with Task 4 completion |

---

## 4. Instructions for Codex Independent Review

1. Verify git branch is `codex/sqlite-auth` based on commit `25ea0f1`.
2. Inspect the commit sequence: dependencies, auth package, JWT/CLI, API routes, and documentation.
3. Run `make test`, `make lint`, and `git diff --check`.
4. Verify that no secrets are committed and `.env.example` contains placeholders only.
5. Verify that `POST /ask` rejects unauthenticated requests with 401, while `GET /subjects` remains public.
6. Verify that `POST /ingest` remains absent (404).
7. Confirm that existing document manifests and index metadata are preserved when sharing the SQLite database.
8. Stop for review; do not push, create a PR, or merge.

---

## 5. Codex Independent Review and Follow-up Fixes

Codex independently reran the suite and inspected the authentication flow. It found and fixed the following issues in a follow-up commit:

- The FastAPI `get_user_store` dependency now closes its request-scoped SQLite connection in a `finally` block.
- The local account CLI no longer accepts plaintext passwords as command-line arguments, which could expose them through shell history or process listings. It requires a TTY and non-echoing password confirmation.
- JWT configuration now accepts only `HS256`, requires configured secrets to contain at least 32 UTF-8 bytes, and no longer suppresses PyJWT's weak-key warning.

After these fixes, Codex reran `make test` (174 passed, 1 deselected), `make lint` (passed), and `git diff --check` (passed). The branch remains local and unpushed.

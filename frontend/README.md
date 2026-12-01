# G62 Academic Assistant — Student & Faculty Frontend

Single-page web interface for the **RAG-Based Academic Assistant for Indian University Syllabi** (B.Tech CSE Major Project, GLA University). Built with React 19 and Vite 8, connecting to the plain Python FastAPI backend.

---

## 1. Architecture & Design Principles

- **Single Application Backend**: FastAPI is the only backend. No separate Node server, no LangChain, and no external runtime services.
- **Same-Origin API via Vite Proxy**: Development server proxies `/auth`, `/login`, `/subjects`, `/ask`, and `/ingest` to `http://127.0.0.1:8000` (configurable via `BACKEND_URL` / `VITE_BACKEND_URL`). Browser code uses relative API paths.
- **Session & Token Storage**:
  - Signed JWT access tokens are stored strictly in `sessionStorage`.
  - Passwords are submitted directly over JSON payload to `/auth/login` and held in form memory while signing in; never persisted to browser storage or logged.
  - Tokens are attached as `Authorization: Bearer <token>` only to protected routes (`/ask`, `/ingest`).
  - Sessions are automatically cleared upon user logout or upon receiving HTTP 401 (expired/invalid token).
- **Strict Role Separation**:
  - `student`: Access to subject-filtered grounded queries and citation inspection. The document upload form is never rendered or accessible to students.
  - `admin` (Faculty): Access to document upload and indexing panel (`POST /ingest`) plus query interface.
- **Verbatim Grounded Answers & Exact Refusal**:
  - Answers from the generation service are rendered verbatim.
  - Unsupported queries render the exact refusal string: `Not found in the provided sources` with zero fabricated advice.
  - Citations display stored metadata: `source_file`, `unit`, `page`, `page_kind`, `snippet`. Physical PDF pages (`pdf_page`) are explicitly distinguished from DOCX logical pages (`docx_logical`). Source links and page numbers are never synthesized.
- **No External Assets**: System fonts, inline SVG/symbols, semantic accessible markup, and keyboard-navigable controls (`:focus-visible`).

---

## 2. Commands

From the repository root:

- `make frontend-install`: Install dependencies using `npm ci`.
- `cd frontend && npm test`: Run deterministic API client unit tests using Node's built-in test runner (`node --test`).
- `make frontend-dev`: Start local Vite development server on `http://127.0.0.1:5173`.
- `make frontend-build`: Build production assets in `frontend/dist/`.

---

## 3. Local Synthetic Smoke-Test Guide

> [!NOTE]
> This guide is for local development and synthetic smoke validation only. It does not constitute formal semantic evaluation or benchmark metrics.

Automated HTTP integration (from the repository root):
```bash
make sample
.venv/bin/python frontend/scripts/http_smoke.py
```
This starts temporary loopback FastAPI/Vite processes, uses isolated SQLite/Qdrant/cache directories and random test credentials, and stops the processes afterward. It checks proxy routing, both roles, upload, PDF citation provenance, student 403, invalid-token 401, and a deliberately forced fake-provider refusal. It does not exercise browser clicks, browser storage, or semantic answer quality.

### Step 1: Configure Local Environment
Run `make setup`, `make frontend-install`, and `make sample` first. Edit your ignored repository-root `.env` (copy `.env.example` only if no `.env` exists). Use fake providers, a generated JWT secret, and separate smoke-test storage paths so existing indexes are preserved:
```bash
APP_ENV=development
EMBEDDING_PROVIDER=fake
GENERATION_PROVIDER=fake
SUBJECTS='["Database Management Systems", "Cryptography", "Soft Computing"]'
SQLITE_PATH=data/cache/frontend-smoke/metadata.sqlite3
QDRANT_PATH=data/cache/frontend-smoke/qdrant
CACHE_DIR=data/cache/frontend-smoke/ingestion
EMBEDDING_CACHE_DIR=data/cache/frontend-smoke/embeddings
# Generate a local JWT secret: .venv/bin/python -c "import secrets; print(secrets.token_hex(32))"
# Set JWT_SECRET to that generated value; do not commit .env.
```

This temporary three-subject override is only for the isolated synthetic DBMS smoke guide; keep the normal approved subjects for real project use.

### Step 2: Create Test Accounts
Generate local student and faculty/admin accounts using the local CLI:
```bash
.venv/bin/academic-auth create-user --username student1 --role student
.venv/bin/academic-auth create-user --username faculty1 --role admin
```
*(Enter secure test passwords at the non-echoing prompts, e.g. `studentpass123` and `facultypass123`)*

### Step 3: Launch Backend & Frontend
Terminal 1 (Backend):
```bash
make run
```
*(Backend runs on `http://127.0.0.1:8000`)*

Terminal 2 (Frontend):
```bash
make frontend-dev
```
*(Frontend runs on `http://127.0.0.1:5173`)*

### Step 4: Faculty Document Ingestion Walkthrough
1. Open `http://127.0.0.1:5173` in a web browser.
2. Sign in as `faculty1` with role `admin`.
3. Verify the **Upload Course Documents** panel is active.
4. Select `data/sample/generated/synthetic_dbms.pdf`.
5. Select Subject: `Database Management Systems`.
6. Select Document Type: `notes`.
7. Leave Unit blank: the generated PDF contains both Unit I and Unit II. Year is optional.
8. Click **Upload Document**.
9. Observe the outcome card:
   - Status badge: `INDEXED` (or `UNCHANGED` on repeat upload).
   - Display file: `synthetic_dbms.pdf` (no internal server path displayed).
   - Nonzero chunk counts.

### Step 5: Student Grounded Query Walkthrough
1. Click **Log Out** in the header. Verify session is cleared and sign-in screen reappears.
2. Sign in as `student1` with role `student`.
3. Confirm that the Document Ingestion panel is **not** visible.
4. Select Subject: `Database Management Systems`.
5. Enter Question: `What is the primary key of Student in CampusLab?`
6. Click **Ask Question**.
7. Observe the generated answer and the expandable **Source Citations** section. Verify that citations display:
   - Source: `synthetic_dbms.pdf`
   - Unit: `Unit 1`
   - Provenance: `Page X (physical PDF)`
   - Exact snippet quote.
8. Ask an unsupported question: `unsupported: What is the primary key of Student?`
9. The `unsupported` prefix deliberately triggers the fake generator refusal. This checks display behavior only. Verify exact refusal: `Not found in the provided sources` with no citations or fabricated advice.

### Step 6: Session Invalidation & Expiration Verification
1. In browser DevTools, edit the `g62_academic_session` entry in sessionStorage: replace only its `token` value with `invalid`, preserving the other fields.
2. Reload the page, then submit a query or upload. The backend returns HTTP 401; the UI should clear the session and display the sign-in form with an expiration alert.
3. Clearing sessionStorage alone does not change React's in-memory state; reload after clearing it to verify the signed-out screen.

The manual browser walkthrough remains unverified in the Codex review session because local browser control is disabled. The automated HTTP and component-render checks are recorded separately in the Task 6 report.

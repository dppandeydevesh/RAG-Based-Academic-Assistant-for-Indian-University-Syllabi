# G62 Academic Assistant — Student & Faculty Frontend

Single-page web interface for the **RAG-Based Academic Assistant for Indian University Syllabi** (B.Tech CSE Major Project, GLA University). Built with React 19 and Vite 8, connecting to the deterministic plain Python FastAPI backend.

---

## 1. Architecture & Design Principles

- **Single Application Backend**: FastAPI is the only backend. No separate Node server, no LangChain, and no external runtime services.
- **Same-Origin API via Vite Proxy**: Development server proxies `/auth`, `/login`, `/subjects`, `/ask`, and `/ingest` to `http://127.0.0.1:8000` (configurable via `BACKEND_URL` / `VITE_BACKEND_URL`). Browser code uses relative API paths.
- **Session & Token Storage**:
  - Signed JWT access tokens are stored strictly in `sessionStorage`.
  - Passwords are submitted directly over JSON payload to `/auth/login` and never stored, cached, or logged.
  - Tokens are attached as `Authorization: Bearer <token>` only to protected routes (`/ask`, `/ingest`).
  - Sessions are automatically cleared upon user logout or upon receiving HTTP 401 (expired/invalid token).
- **Strict Role Separation**:
  - `student`: Access to subject-filtered grounded queries and citation inspection. The document upload form is never rendered or accessible to students.
  - `admin` (Faculty): Access to document upload and indexing panel (`POST /ingest`) plus query interface.
- **Verbatim Grounded Answers & Exact Refusal**:
  - Answers from the generation service are rendered verbatim.
  - Unsupported queries render the exact refusal string: `Not found in the provided sources` with zero fabricated advice.
  - Citations display stored metadata: `source_file`, `unit`, `page`, `page_kind`, `snippet`, and retrieval scores. Physical PDF pages (`pdf_page`) are explicitly distinguished from DOCX logical section breaks (`docx_logical`). Source links and page numbers are never synthesized.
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

### Step 1: Configure Local Environment
Ensure `.env` in the repository root has local fake providers and a valid JWT secret:
```bash
APP_ENV=development
EMBEDDING_PROVIDER=fake
LLM_PROVIDER=fake
JWT_SECRET=0123456789012345678901234567890123456789
```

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
3. Verify the **Document Ingestion Pipeline** panel is active.
4. Select `data/sample/generated/synthetic_dbms.pdf`.
5. Select Subject: `Database Management Systems`.
6. Select Document Type: `notes`.
7. Enter Unit: `1`, Year: `2026`.
8. Click **Upload and Index Document**.
9. Observe the outcome card:
   - Status badge: `INDEXED` (or `UNCHANGED` on repeat upload).
   - Display file: `synthetic_dbms.pdf` (no internal server path displayed).
   - Document ID and chunk counts.

### Step 5: Student Grounded Query Walkthrough
1. Click **Log Out** in the header. Verify session is cleared and sign-in screen reappears.
2. Sign in as `student1` with role `student`.
3. Confirm that the Document Ingestion panel is **not** visible.
4. Select Subject: `Database Management Systems`.
5. Enter Question: `What is B+ tree indexing?`
6. Click **Ask Question**.
7. Observe the generated answer and the expandable **Verified Source Citations** section. Verify that citations display:
   - Source: `synthetic_dbms.pdf`
   - Unit: `Unit 1`
   - Provenance: `Page X (physical PDF)`
   - Exact snippet quote.
8. Ask an unsupported question: `What is quantum entanglement in cryptography?`
9. Verify exact refusal: `Not found in the provided sources` with no citations or fabricated advice.

### Step 6: Session Invalidation & Expiration Verification
1. Manually clear session in browser DevTools (`sessionStorage.clear()`) or supply an invalid token.
2. Submit a query or upload.
3. Observe automatic redirection to the sign-in form with an actionable session expiration alert.

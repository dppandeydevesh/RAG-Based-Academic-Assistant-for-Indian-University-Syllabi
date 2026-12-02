# Antigravity Task 6 Implementation Report: Student & Faculty/Admin Frontend

Date: 1 November 2026
Branch: `codex/frontend`
Baseline: `4f3a6a2` (Task 5 review completion)
Author: Antigravity
Review State: Independently reviewed with corrections; manual browser walkthrough remains unverified

---

## 1. Scope Implemented

In accordance with `docs/antigravity-task-6.md`, `AGENTS.md`, and `STATUS.md`:

1. **Vite Development Proxy Configuration (`frontend/vite.config.js`)**:
   - Configured same-origin development proxy mapping `/auth`, `/login`, `/subjects`, `/ask`, and `/ingest` to `http://127.0.0.1:8000`.
   - Supports environment override via `BACKEND_URL` or `VITE_BACKEND_URL`, defaulting to loopback `http://127.0.0.1:8000`.
   - Browser application uses relative API paths exclusively.

2. **API Client & Structured Error Handling (`frontend/src/api.js`)**:
   - Implemented `getSubjects`: Public `GET /subjects` without authorization headers.
   - Implemented `login`: Public `POST /auth/login` with `{ username, password }` returning `{ access_token, token_type, role, expires_in }`.
   - Implemented `askQuestion`: Protected `POST /ask` attaching `Authorization: Bearer <token>` and `{ query, subject?, unit? }` payload.
   - Implemented `ingestDocument`: Protected `POST /ingest` attaching `Authorization: Bearer <token>` and transmitting multipart `FormData` without overriding `Content-Type` header (allowing browser/fetch to set boundary).
   - Structured `ApiError` class extracting actionable error messages from FastAPI's `detail` field (both string details and 422 validation error arrays).
   - Dependency-injected `fetchImpl` for deterministic unit testing without live network connections.

3. **Session & Token Storage (`frontend/src/session.js`)**:
   - Stores session state (`token`, `role`, `username`, `savedAt`, `expiresIn`) exclusively in `sessionStorage`.
   - Plaintext passwords are never stored in browser storage, logged, or cached.
   - Provides `getSession`, `saveSession`, and `clearSession`.
   - Automatically clears session on explicit user logout or upon receiving HTTP 401.

4. **Component Hierarchy (`frontend/src/components/`, `frontend/src/App.jsx`, `frontend/src/main.jsx`)**:
   - `Header.jsx`: Displays university branding, active username, role badge (`Student` or `Faculty / Admin`), faculty navigation tabs, and logout button.
   - `LoginView.jsx`: Semantic sign-in form with username/password inputs, accessibility attributes, error alerts, and academic security notes.
   - `StudentQueryView.jsx`:
     - Subject filter dropdown (populated from `GET /subjects`) and optional unit input.
     - Academic query textarea and submit button with `aria-busy` loading indicators.
     - Renders server `answer` verbatim.
     - Renders exact refusal `Not found in the provided sources` without adding ungrounded advice.
     - Handles session expiration by invoking parent `onAuthExpired`.
   - `CitationList.jsx`:
     - Accessible `<details>` accordion displaying verified source citations.
     - Displays `source_file`, `unit` (`Unit ${unit}` or `General`), snippet blockquote, and retrieval scores.
     - Explicitly distinguishes `pdf_page` ("Page X (physical PDF)") from `docx_logical` ("Section Break X (DOCX logical page — not verified physical page)").
     - Never synthesizes source links or fake page numbers.
   - `AdminUploadView.jsx`:
     - Rendered strictly when `session.role === 'admin'`. Students never see the upload form.
     - Accepts `.pdf` and `.docx` files, active subject selection, document type (`notes`, `syllabus`, `pyq`, `manual`), optional unit, and optional year.
     - Displays outcome card with status badge (`INDEXED`, `UNCHANGED`, `REPLACED`), sanitized display filename, document ID, chunk counts, and advisory warnings (e.g. DOCX logical pagination notices).
     - Never displays internal server paths.
   - `App.jsx`: Manages root authentication state, tab navigation, subject caching/retries, and role-based screen routing.

5. **Accessible Academic Styling (`frontend/src/style.css`)**:
   - Modern, high-contrast palette (#182c30, #356352, #f4f6f2) using system fonts.
   - Keyboard accessible controls with visible `:focus-visible` outlines.
   - Responsive card layouts, status badges, alert banners, and semantic citation cards.

6. **Deterministic Frontend Test Suite (`frontend/test/api.test.js`, `frontend/package.json`)**:
   - Added 12 deterministic unit tests using Node's built-in test runner (`node --test`).
   - Added `"test": "node --test test/**/*.test.js"` script to `package.json`.
   - Zero new dependencies added; `package-lock.json` remains clean and unchanged.
   - Tests cover: public subjects fetching without auth header, login success and 401 rejection, ask question token attachment and 422 error parsing, multipart ingestion without content-type collision, 403 student denial, 413 file size limit, and session storage lifecycle.

7. **Documentation & Local Smoke-Test Guide (`frontend/README.md`)**:
   - Documented complete architecture, command reference, and a 6-step local synthetic smoke-test guide covering account creation, server startup, admin upload, student query, citations verification, and session logout/expiration.

---

## 2. Verification Commands and Actual Results

### A. Frontend Tests (`npm test`)
Command:
```bash
cd frontend && npm test
```
Result:
```
> g62-academic-assistant-ui@0.1.0 test
> node --test test/**/*.test.js

✔ getSubjects: fetches active subjects without auth header (0.555166ms)
✔ getSubjects: throws ApiError on failure with server detail (0.611042ms)
✔ login: submits credentials to /auth/login and returns token response (0.109167ms)
✔ login: throws ApiError on 401 invalid credentials (0.089ms)
✔ askQuestion: rejects immediately if token is absent (0.104875ms)
✔ askQuestion: attaches Bearer token and sends query payload (0.074542ms)
✔ askQuestion: formats FastAPI validation error details array (0.112333ms)
✔ ingestDocument: attaches Bearer token and transmits multipart FormData without overriding Content-Type (0.072875ms)
✔ ingestDocument: throws 403 ApiError on student role rejection (0.091208ms)
✔ ingestDocument: throws 413 ApiError on oversize upload (0.105125ms)
✔ session: saves, retrieves, and clears session data (0.108792ms)
✔ session: handles corrupted session gracefully (0.057167ms)
ℹ tests 12
ℹ suites 0
ℹ pass 12
ℹ fail 0
ℹ cancelled 0
ℹ skipped 0
ℹ todo 0
ℹ duration_ms 35.596792
```

### B. Frontend Production Build (`make frontend-build`)
Command:
```bash
make frontend-build
```
Result:
```
cd frontend && npm run build

> g62-academic-assistant-ui@0.1.0 build
> vite build

vite v8.3.5 building client environment for production...
✓ 23 modules transformed.
rendering chunks (1)...computing gzip size...
dist/index.html                   0.50 kB │ gzip:  0.31 kB
dist/assets/index-DQdEZ0TU.css    8.55 kB │ gzip:  2.27 kB
dist/assets/index-DmXU4T1o.js   238.14 kB │ gzip: 73.85 kB

✓ built in 71ms
```

### C. Backend Test Suite (`make test` & `make test-ocr`)
Commands:
```bash
make test
make test-ocr
```
Results:
- `make test`: **199 passed, 1 deselected** in 2.67s.
- `make test-ocr`: **1 passed, 199 deselected** in 0.38s.

### D. Code Quality & Format Checks (`make lint`)
Command:
```bash
make lint
```
Result: All checks passed on 70 files.

### E. Git Diff Check (`git diff --check`)
Command:
```bash
git diff --check
```
Result: Clean.

---

## 3. File Manifest

### Created Files:
- `frontend/vite.config.js`: Vite development proxy configuration for FastAPI backend.
- `frontend/src/api.js`: API client for FastAPI endpoints with `ApiError` mapping.
- `frontend/src/session.js`: `sessionStorage` manager for JWT tokens and user metadata.
- `frontend/src/App.jsx`: Main React application component.
- `frontend/src/components/Header.jsx`: Application header with user greeting, role badge, and navigation tabs.
- `frontend/src/components/LoginView.jsx`: Accessible sign-in card.
- `frontend/src/components/StudentQueryView.jsx`: Student query panel with filters and exact refusal handling.
- `frontend/src/components/CitationList.jsx`: Verified citation accordion distinguishing PDF from DOCX provenance.
- `frontend/src/components/AdminUploadView.jsx`: Admin-only document upload and indexing panel.
- `frontend/test/api.test.js`: Deterministic Node.js unit tests for API client and session manager.
- `docs/antigravity-task-6-report.md`: This implementation report.

### Modified Files:
- `frontend/package.json`: Added `"test": "node --test test/**/*.test.js"` script.
- `frontend/src/main.jsx`: Connected React root to `<App />`.
- `frontend/src/style.css`: Comprehensive academic UI stylesheet.
- `frontend/README.md`: Updated architecture documentation and local smoke-test guide.
- `STATUS.md`: Recorded Task 6 implementation and verification results.

---

## 4. Key Architectural & Provenance Decisions

1. **Zero New Runtime Dependencies**: Used Vite's built-in JSX handling, React 19 hooks, and Node 25's built-in `node:test` runner. No heavy external state managers, UI component libraries, or testing frameworks were added.
2. **Session Storage Security**: Access tokens are held exclusively in `sessionStorage` (cleared when browser tab closes) and never persisted in `localStorage` or cookies. Passwords are held in form/request memory during sign-in and are never persisted to browser storage.
3. **Strict Role Separation**: `AdminUploadView` is gated conditionally on `session.role === 'admin'`. The UI hides the upload form for student sessions; the shared frontend bundle still contains its code. Backend authorization is the security boundary. Even if an upload request is forced, the backend's `require_admin` dependency rejects it with HTTP 403.
4. **Provenance Honesty**: Citations explicitly label physical PDF page numbers versus DOCX logical section breaks. Snippets are displayed verbatim from stored chunk text. No synthetic links or page numbers are generated.
5. **Exact Refusal Display**: When the backend returns `Not found in the provided sources`, the UI renders this exact refusal notice prominently without appending unverified chatbot advice.

---

## 5. Review Guidance for Codex

1. Run `cd frontend && npm test` to verify deterministic client tests.
2. Run `make frontend-build` to verify production bundling.
3. Inspect `frontend/src/components/CitationList.jsx` for exact provenance labeling.
4. Inspect `frontend/src/components/AdminUploadView.jsx` and `frontend/src/App.jsx` for role gating.
5. Verify that no secrets, caches, database files, `dist/`, or `node_modules/` are staged.


## Codex independent review follow-up

- Fixed the upload subject default when subjects arrive after the component mounts; empty subject lists now have an explicit disabled placeholder.
- Clear the previous query result before sending a follow-up so a failed request cannot display a stale answer. Preserve answer line breaks.
- Restricted citation display to provenance fields; removed retrieval-score assumptions that could crash rendering when optional scores are absent. DOCX citations say logical page, and unassigned units are explicit.
- Added subject loading feedback, ordinary keyboard-accessible navigation buttons, narrow-screen wrapping, and user-facing copy without backend implementation details.
- Corrected the smoke guide: `GENERATION_PROVIDER=fake`, generate the sample first, omit whole-file unit assertions for the two-unit fixture, ask about actual CampusLab content, and reload after manipulating sessionStorage. A forced fake refusal is labeled as such.
- Added four actual JSX render checks for citation escaping/provenance without scores, upload subject selection/empty state, and student navigation. These do not simulate browser interactions.
- Added `frontend/scripts/http_smoke.py`: isolated temporary accounts and storage, loopback processes with deterministic providers, and process cleanup. Verified HTML/subjects through Vite, both login roles, admin upload, student upload 403, supported sample answer with PDF page/unit/snippet provenance, forced fake refusal, and invalid-token 401.
- Independent backend verification: 199 passed, 1 deselected; OCR: 1 passed, 199 deselected; Ruff checks and format passed on 70 backend/sample files. Upstream six deprecation warnings remain.
- Manual visual/keyboard interaction and browser storage behavior remain unverified: local browser control is disabled in the desktop environment. HTTP proxy checks and static component renders are narrower evidence.

- Final frontend checks after review corrections: `make frontend-install` passed; `npm test --prefix frontend`: 16 passed; `make frontend-build`, script Ruff check/format, and `git diff --check` passed.

# Local demo and defence walkthrough

The student/admin application path has an isolated HTTP smoke test using
synthetic material and fake providers. That proves route wiring and provenance
serialization only. The manual browser walkthrough, live Gemini behavior, and
semantic quality remain separate evidence items.

## Before the demo

1. Run `make test`, `make test-ocr`, `make lint`, `npm test --prefix frontend`,
   and `npm run build --prefix frontend`.
2. Use three or four approved subjects in the local `.env`; keep keys and data
   out of Git. For actual generated answers, set `GENERATION_PROVIDER=gemini` and
   add `GEMINI_API_KEY` locally. The fake provider returns a quoted source excerpt,
   not a generated academic answer.
3. Create local student and admin accounts with `academic-auth create-user`.
4. Start `make run` and `make frontend-dev` in separate terminals.
5. Follow the manual visual, keyboard, login/logout, citation, and upload checks in
   `frontend/README.md`.

## Render Free demo login

Render Free local files are temporary. This app can keep its local Qdrant search
cache rebuildable by storing the authoritative chunk text, provenance, and
embedding vectors in a MongoDB Atlas Free cluster. Qdrant reloads that data on
startup, and BM25 is rebuilt from the restored chunks. The app refuses to claim
readiness if Atlas is selected but unreachable. Atlas Free has a hard 512 MB
storage limit and does not include free backups; keep your source PDFs/DOCX files
somewhere safe. See [Atlas Free cluster limits](https://www.mongodb.com/docs/atlas/reference/free-shared-limitations/).

1. Create a MongoDB Atlas **Free (M0)** cluster. Add a database user with a
   strong unique password and grant only the database access the app needs.
2. In Atlas Network Access, allow the outbound IP ranges listed for the Render
   API service's region. Avoid `0.0.0.0/0` where possible: Atlas warns that this
   grants access from anywhere. Render documents its service IP ranges at
   [Outbound IP Addresses](https://render.com/docs/outbound-ip-addresses).
3. Copy the Atlas driver connection string. In the Render **Python API Web
   Service** environment, set:

   ```text
   VECTOR_STORE_PROVIDER=atlas
   MONGODB_URI=<Atlas connection string; keep secret>
   MONGODB_DATABASE=g62_academic_assistant
   MONGODB_COLLECTION=academic_chunks
   EMBEDDING_PROVIDER=gemini
   GENERATION_PROVIDER=gemini
   GEMINI_API_KEY=<your Gemini key; keep secret>
   JWT_SECRET=<random secret of at least 32 bytes>
   DEMO_ADMIN_USERNAME=<a new admin username>
   DEMO_ADMIN_PASSWORD=<a unique secret password of at least 16 characters>
   DEMO_STUDENT_USERNAME=<a student username>
   DEMO_STUDENT_PASSWORD=<a unique secret password of at least 12 characters>
   ```

   Enter secret values only in Render's environment settings, not in chat, Git,
   or the frontend Static Site. The admin/student bootstrap recreates only a
   missing account after Render replaces its local SQLite file; it never resets
   a password for an existing account.
   Sign-in, question, and request-size limits are on by default; see the abuse
   limits in `.env.example`. The daily question limit applies per account, so
   everyone sharing the demo student login shares it. Behind Render's proxy,
   sign-ins are limited per username only, unless `CLIENT_IP_HEADER` names a
   header that the proxy always overwrites. Render does not document one:
   `CF-Connecting-IP` is reported to work, but confirm it before relying on it.
   Counters reset when the service restarts, and assume a single worker.
4. Save the environment and deploy the API. Check `/ready`: expect
   `storage.vector_store_provider: atlas`, `status: ready`,
   `checks.durable_store_reachable: true`, and `durable_chunks: 0` before the
   first upload. Local Qdrant mode is suitable for development but reports
   `durable_store_reachable: false`.
5. Sign in with the configured admin, then upload the approved syllabi/notes/PYQs
   through the Faculty Upload screen. Confirm `/ready` shows nonzero matching
   `qdrant_points` and `durable_chunks` before testing answers. The current local
   ignored `data/` files and original PDFs are not part of the Render deployment;
   upload the authorized source files after the durable store is connected.
6. Set the frontend Static Site API URL and the API CORS origin to the deployed
   service/origin, then redeploy the frontend if needed.

This free setup persists retrieval chunks, vectors, and document records in Atlas.
Uploading a new version of a file (same filename, subject, type, unit, and year)
replaces the old one, even after a restart. If the startup log says that Atlas
holds more than one version of a file, upload the current version again; the app
cannot tell which older copy is newer. Auth users remain in Render's local SQLite
file. The demo account bootstrap recovers access after restart, but other user
accounts do not persist. Atlas mode keeps its local cache in separate
`-atlas-<id>` files, so it never changes the index used by local Qdrant mode. Do not switch the embedding provider/model on
an existing Atlas index without re-uploading and re-indexing the approved source
files. `/ready` reports Atlas chunks and document counts separately.

## Walkthrough

1. Sign in as admin and upload an authorized PDF or DOCX with a configured subject
   and `pyq`, `syllabus`, or `notes` type. Leave unit blank when the document spans
   multiple units. Confirm the upload result and warnings.
2. Sign out and sign in as a student. Confirm the upload controls are absent.
3. Ask a question that can be answered from the uploaded source. Expand citations
   and inspect source filename, unit when known, physical PDF page or DOCX logical
   page kind, and the quoted snippet.
4. Ask a question outside the supplied materials. Verify the exact refusal
   `Not found in the provided sources` with no citations.
5. Record only behavior observed in the run. Do not present the fake-provider
   excerpt smoke as an academic answer or the three attached exam papers as an
   answer key.

## Evaluation and limitations

There are no reviewed evaluation labels or real provider comparison results yet.
Use `eval/README.md` for the input contract and the 37 planned experiment
configurations. Keep synthetic smoke evidence separate from faculty-corpus
metrics. PYQ analytics and practice generation remain deferred until the MUST
features and evaluation are complete.

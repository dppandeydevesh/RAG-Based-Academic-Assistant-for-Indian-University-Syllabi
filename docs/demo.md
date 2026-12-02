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

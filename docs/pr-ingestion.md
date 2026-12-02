# Proposed PR: feat: add source-preserving PDF and DOCX ingestion

The repository needs an inspectable document-processing boundary before retrieval
and generation can consume academic material. This change adds a local ingestion
CLI/library that produces versioned JSON chunks with subject/unit/type/year tags,
source filenames, and page provenance. It includes PDF text extraction, bounded
Tesseract fallback, DOCX body/table extraction, section-aware overlap, deterministic
IDs, and an atomic content/configuration-addressed cache.

It also establishes the shared FastAPI/React module layout, dependency lockfiles,
original synthetic samples, setup/architecture/demo documentation, and the team PR
workflow. FastAPI currently provides liveness only; the frontend is a clearly
labelled scaffold. Authenticated upload, retrieval, generation, and evaluation
remain separate follow-up changes.

The branch includes the shared CodeQL workflow from `main` and fills its empty
language matrix with Python and JavaScript/TypeScript. This makes the intended
analysis targets explicit; execution in GitHub Actions is still unverified.

## Review and handoff

- Core handoff: `IngestionResult` / `Chunk` / `ChunkMetadata` in
  `backend/app/ingestion/models.py`; later indexing consumes these contracts.
- Shared files: configuration, root run commands, lockfiles, module directories,
  and project/team documentation. Review these before parallel feature work.
- PDF provenance uses physical pages. DOCX uses explicit `docx_logical` labels and
  warnings; export to PDF for exact printed-page citations.
- Unknown units stay null, conflicting supplied units fail, and ambiguous OCR
  labels do not silently inherit a previous unit. Review source text before indexing.
- The source-only answering/refusal contract is documented but not implemented yet.

## Validation

- `make test`: 52 deterministic tests passed.
- `make test-ocr`: 1 real Tesseract test passed.
- `make lint`: passed.
- `npm run build` in `frontend`: passed.
- Local Uvicorn HTTP check: `/health` returned 200 and explicit RAG-not-implemented status.
- CLI: PDF 2 pages / 4 chunks, DOCX 2 logical pages / 4 chunks, scan 1 page / 2 OCR
  chunks. Repeated unchanged PDF ingestion confirmed a cache hit.
- Synthetic PDF and DOCX rendering visually checked; ignore rules and diff whitespace checked.

Local evidence uses Python 3.13.9 and Tesseract 5.5.1. Tests emit upstream SWIG and
Starlette/httpx deprecation warnings. No GitHub CI, Python 3.11 run, live Gemini
call, or real-corpus evaluation is claimed. `make eval` intentionally exits 2
until the actual harness is implemented.

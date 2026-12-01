# Setup and local operation

## Prerequisites

- Python 3.11 or newer and uv. Exact Python packages are recorded in `uv.lock`.
- Node.js satisfying `frontend/package.json` (`^20.19.0 || >=22.12.0`) and npm.
  Exact frontend packages are recorded in `frontend/package-lock.json`.
- make and Tesseract with `eng` language data on PATH. On macOS, install using
  `brew install tesseract`; on Debian/Ubuntu use
  `sudo apt-get install tesseract-ocr tesseract-ocr-eng`. Digital PDFs/DOCX can be
  processed without Tesseract with `OCR_ENABLED=false`, but scans then need OCR.
- Run commands from the repository root. Do not upload faculty material or keys to Git.

## First run (nine commands after prerequisites)

```sh
cp -n .env.example .env
make setup
make test
make test-ocr
make ingest-sample
make frontend-install
make frontend-build
make run
```

In a second terminal at the repository root, run the ninth command:

```sh
make frontend-dev
```

Backend: `http://127.0.0.1:8000/health`; API documentation:
`http://127.0.0.1:8000/docs`. Frontend: use the local URL printed by Vite.
Stop development servers with Ctrl-C. The API includes public health/subject
discovery, login, protected student/admin query, and admin-only document upload.
Use generated sample material for a smoke run; provider-backed generation needs
`GEMINI_API_KEY` in the ignored `.env` file.

`make setup` installs an editable backend package into `.venv`; no activation is
necessary. If using a restricted shell, set `UV_CACHE_DIR` to a writable temporary
directory. The first setup requires network access; subsequent ingestion and tests
use only local files and Tesseract. No model downloads or API keys are needed.

## Ingest authorized material

The current `.env.example` lists the four approved project subjects. Keep local
changes to the subject list in ignored `.env`, and use an exact configured name.

```sh
.venv/bin/python -m app.ingestion.cli 'data/raw/my_notes.pdf' \
  --subject 'Cryptography' --doc-type notes --year 2026 \
  --output data/processed/my_notes.json
```

`--doc-type` accepts `syllabus`, `notes`, `pyq`, or `manual`. `--unit 2` asserts that
the whole document is from unit 2; a conflicting detected heading fails ingestion
instead of silently mistagging chunks. Omit it for multi-unit documents. When
neither a heading nor a tag provides a unit, the value stays null with a warning.

The JSON contains cleaned pages, chunks, metadata, SHA-256 document identity,
pipeline version, warnings, and `cache_hit`. Chunks always stay within a page and
unit/topic section. Overlap is applied only within that section. Short sections
and final windows may be below the nominal chunk size.

For the generated DOCX, change the input to
`data/sample/generated/synthetic_dbms.docx` and choose a distinct output. For real
OCR, use `data/sample/generated/synthetic_dbms_scan.pdf`. Review source snippets
and warnings before later indexing. DOCX logical page numbers are not printed-page citations.

## Configuration and caching

`.env.example` lists every active ingestion switch with defaults. `CHUNK_SIZE`
and `CHUNK_OVERLAP` count a deterministic words/punctuation approximation, not a
provider-specific tokenizer. The planned chunk-size experiments use that same
definition and must record it. `OCR_MIN_CHARACTERS` triggers fallback when a PDF
page has little extractable text. OCR limits, timeout, language, file size, page
count, and DOCX expansion limits are configurable.

The cache is keyed by source bytes, filename, tags, all ingestion settings, and
pipeline version. Reprocessing identical input skips extraction/OCR/chunking.
Retagging, renaming, changing content/settings, or a pipeline version bump creates
a new entry. `--force` rebuilds an entry; `--no-cache` avoids cache reads/writes.
Atomic replacement prevents partial JSON files. Keep the cache local; it contains
source text. Old entries are not automatically deleted. After changing Tesseract
or its language data, use `--force` because OCR binary versions are not in the key.
Embedding caching will be a separate feature in the next milestone.

## Failure handling and verification

- Malformed/encrypted PDFs, bad DOCX archives, unsupported extensions, size/page
  limits, empty documents, invalid tags, and unit conflicts produce clear errors.
- Missing Tesseract, missing language data, timeouts, and oversized raster pages
  fail with actionable messages. Blank pages remain in page provenance; no chunks
  are emitted for them. A wholly unreadable document is rejected without caching.
- DOCX includes body paragraphs and tables. Embedded-image text, headers/footers,
  textboxes, section-layout changes, and automatic pagination require PDF export.
- PDF tables/multiple columns/equations are text-extracted, not structurally
  reconstructed. Native text on mixed text/image pages can prevent fallback from
  detecting image-only content. Manual source QA is necessary.
- `make test` is deterministic and does not require Tesseract. `make test-ocr`
  uses the real executable on a generated image-only page and fails if missing.
- `make lint` verifies formatting and lint. `make eval-validate` checks the full
  reviewed evaluation set. `make eval` scores recorded matrix predictions and
  fails with a `not_run` summary until all required runs are present; it does not
  create or fabricate predictions.

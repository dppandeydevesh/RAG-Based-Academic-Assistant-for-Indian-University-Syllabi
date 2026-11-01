# RAG-Based Academic Assistant for Indian University Syllabi

GLA University Mathura · B.Tech CSE major project · Group G62

Citation-grounded RAG assistant for Indian university syllabi. Answers student questions only from approved syllabus, notes and PYQs, cites document/unit/page, and refuses when the answer isn't in the sources. Hybrid retrieval, PYQ analytics, quiz generation. FastAPI + React + Gemini. GLA University major project (G62).

The description above preserves the shared repository's project goal; implemented
capabilities are distinguished from planned features below.

**Current checkpoint: ingestion foundation.** The local pipeline extracts PDF
and DOCX material, applies OCR when needed, and emits tagged chunks with source
provenance. It does not yet answer questions. The React screen is a scaffold,
and FastAPI currently exposes only `GET /health` (plus generated API docs).

The final system will answer only from a curated knowledge base for three or
four approved subjects, cite its sources, and otherwise return exactly:

> Not found in the provided sources

## Run the checkpoint

Prerequisites: Python 3.11+, [uv](https://docs.astral.sh/uv/getting-started/installation/),
Node.js compatible with the frontend package's `engines`, npm, make, and
[Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html) with English data.
From this repository:

```sh
cp -n .env.example .env
make setup
make test
make test-ocr
make ingest-sample
make run
```

The CLI writes `data/processed/sample.json`. Repeating `make ingest-sample`
demonstrates cache reuse. No Gemini key or paid service is needed for this checkpoint.
See [setup](docs/setup.md) for the frontend and ingestion options.

## Boundaries and next steps

- Implemented: local extraction/OCR, cleaning, unit/topic windows, metadata,
  deterministic chunk IDs, atomic JSON output, and processing cache.
- Scaffolded: one FastAPI backend and React/Vite frontend; clean module boundaries
  for retrieval, generation, analytics, API/auth, and evaluation.
- Planned: Gemini/local embeddings, Qdrant local, BM25/RRF, source-grounded
  generation, JWT faculty/student roles, chat/upload UI, and evaluation harness.
- Later: PYQ analytics and practice generation after all core features work.

DOCX uses clearly labelled **logical pages**; export to PDF for exact physical-page
citations. All sample material is original and synthetic. Real faculty/team files,
keys, caches, generated samples, and indices are excluded from Git.

Read [STATUS.md](STATUS.md) for verified progress, [the next milestone plan](docs/next-milestone.md)
for implementation order, [architecture](docs/architecture.md) for data flow,
[decisions](docs/decisions.md) for tradeoffs, and [demo](docs/demo.md) for the checkpoint walkthrough.
The [evaluation contract](eval/README.md) records the required comparisons;
`make eval` deliberately fails until the real harness exists.

## Team boundaries

1. Data/ingestion: `backend/app/ingestion`, `data`.
2. RAG core: `backend/app/retrieval`, `backend/app/generation`.
3. Backend/auth/admin: `backend/app/api`, shared configuration, FastAPI entry point.
4. Frontend: `frontend`.
5. Evaluation/testing/documentation: `eval`, `backend/tests`, `docs`.

Use small conventional commits and keep `make test` and `make lint` green.
All contributors use the shared [GitHub PR and review workflow](CONTRIBUTING.md).
Implementation is currently local across all five modules, with documented handoffs for later team PRs.
The hard project deadline is **30 November 2026**.

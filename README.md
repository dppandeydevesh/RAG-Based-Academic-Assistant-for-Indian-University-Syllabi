# RAG-Based Academic Assistant for Indian University Syllabi

GLA University Mathura · B.Tech CSE major project · Group G62

Citation-grounded RAG assistant for Indian university syllabi. Answers student questions only from approved syllabus, notes and PYQs, cites document/unit/page, and refuses when the answer isn't in the sources. Hybrid retrieval, PYQ analytics, quiz generation. FastAPI + React + Gemini. GLA University major project (G62).

The description above preserves the shared repository's project goal; implemented
capabilities are distinguished from planned features below.

**Current local implementation:** PDF/DOCX ingestion, local indexing, dense and
BM25/RRF retrieval, grounded Gemini generation, SQLite/JWT roles, protected
admin upload, and the React student/admin flows are implemented. The optional
term-overlap reranker and evaluation harness are being independently reviewed.
Real-corpus evaluation, full browser acceptance, and final defence materials are
still pending.

The final system will answer only from a curated knowledge base for three or
four approved subjects, cite its sources, and otherwise return exactly:

> Not found in the provided sources

## Run locally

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
demonstrates cache reuse. See [setup](docs/setup.md) and
[the frontend smoke guide](frontend/README.md) for authentication and local UI
steps. Provider-backed answers need a Gemini key in the ignored `.env` file.

## Boundaries and next steps

- Implemented: local extraction/OCR, indexing, cached embeddings, Qdrant local,
  hybrid retrieval, source-grounded generation, JWT student/admin access, upload
  API, and React/Vite interfaces.
- In progress: reviewed evaluation harness and experiment predictions; no real
  quality results exist until sources, credentials, and human-reviewed labels are
  available.
- Deferred: PYQ analytics and practice generation until MUST features and
  evaluation are complete.

DOCX uses clearly labelled **logical pages**; export to PDF for exact physical-page
citations. All sample material is original and synthetic. Real faculty/team files,
keys, caches, generated samples, and indices are excluded from Git.

Read [STATUS.md](STATUS.md) for verified progress, [the next milestone plan](docs/next-milestone.md)
for implementation order, [architecture](docs/architecture.md) for data flow,
[decisions](docs/decisions.md) for tradeoffs, and [demo](docs/demo.md) for the checkpoint walkthrough.
The [evaluation workflow](eval/README.md) records the required comparisons and
input contract. `make eval` writes scored/not-run status only from reviewed labels
and recorded predictions; missing runs make it fail without inventing metrics.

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

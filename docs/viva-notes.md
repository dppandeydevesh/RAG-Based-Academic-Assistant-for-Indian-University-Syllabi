# Viva notes

These notes describe the current local design. Replace planned items with measured
results only after they have actually been run and reviewed.

## Project summary

The system retrieves relevant passages from approved course files and asks a
language model to answer from those passages. It returns source citations and
uses the exact refusal `Not found in the provided sources` when it cannot verify
an answer. The backend is FastAPI/Python; the frontend is React/Vite.

## Architecture questions

### Why use RAG instead of fine-tuning?

Course documents can be indexed and replaced without training a new model. RAG
also lets the application attach the source page and snippet used for an answer.
This improves traceability; it does not guarantee that retrieval or generation is
correct, so evaluation and human review are still required.

### How does a document become searchable?

The local ingestion pipeline extracts PDF/DOCX text, uses bounded OCR for scanned
PDF pages, keeps provenance and tags, and creates page/unit/topic chunks. Indexing
stores vectors in local Qdrant and document metadata/manifests in SQLite. Embedding
requests can use the on-disk cache.

### Why use both dense and BM25 retrieval?

Dense retrieval can match related meaning; BM25 can match exact course terms and
acronyms. Reciprocal rank fusion combines their ranked lists without treating
cosine and BM25 scores as if they were the same scale. The optional
`TermOverlapReranker` is a small lexical heuristic, not a trained cross-encoder;
its benefit has not been measured.

### How are citations checked?

The model may cite only IDs from retrieved chunks. The service resolves those IDs
against the retrieved metadata and refuses if no citation can be verified. PDF
page numbers refer to physical pages; DOCX page numbers are logical section
breaks, not verified printed pages.

### How are roles enforced?

SQLite stores normalized account records and password hashes. JWTs identify the
student or admin role. Student/admin users can query; only admin users can upload
documents. Passwords are not stored in browser storage.

## Limitations to state plainly

- The threshold `0.35` is provisional and uncalibrated.
- The local fake embedding provider is deterministic test machinery, not a
  semantic model. Fake generation only quotes retrieved text unless a test fixture
  supplies a response.
- OCR may misread equations, symbols, or table layouts. The three added BCSE1004
  exam papers are question sources, not authoritative answer keys.
- A reviewed 100+ question evaluation set, at least 15 out-of-scope questions,
  provider-based matrix results, and full manual browser acceptance are pending.
- PYQ analytics, practice generation, and Hinglish support are not core accepted
  features yet.

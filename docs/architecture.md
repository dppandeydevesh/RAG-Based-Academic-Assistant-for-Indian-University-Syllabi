# Architecture and data flow

This document separates the implemented ingestion checkpoint from the intended
end-to-end system. One FastAPI backend owns application behavior. React/Vite serves
the frontend; it is not a separate backend service.

```mermaid
flowchart TD
  subgraph Current[Implemented ingestion checkpoint]
    CLI[Local ingestion CLI] --> Validate[Validate file and subject tags]
    Validate --> Cache{Matching processing cache?}
    Cache -->|yes| Result[Versioned ingestion JSON]
    Cache -->|no| Extract[PDF physical pages / DOCX logical pages]
    Extract --> OCR[Low-text PDF pages: bounded Tesseract OCR]
    OCR --> Clean[NFC and whitespace cleaning]
    Clean --> Chunk[Page / unit / topic windows with overlap]
    Chunk --> Provenance[Chunk IDs and source metadata]
    Provenance --> Result
  end
  subgraph Next[Planned core system]
    Faculty[Faculty upload UI] --> Auth[FastAPI JWT student/admin auth]
    Auth --> Validate
    Result --> Embed[EmbeddingClient: Gemini or BGE + disk cache]
    Embed --> Qdrant[VectorStore: Qdrant local]
    Result --> BM25[BM25 index]
    Student[Student chat and subject/unit filters] --> Ask[FastAPI ask]
    Ask --> Retrieve[Filtered dense + keyword search]
    Qdrant --> Retrieve
    BM25 --> Retrieve
    Retrieve --> Fusion[Reciprocal rank fusion / optional rerank]
    Fusion --> Gate[Evidence confidence and support checks]
    Gate --> LLM[LLMClient: source-only Gemini generation]
    LLM --> ValidateAnswer[Validate citations against retrieved chunks]
    ValidateAnswer --> Response[Grounded answer with snippets OR exact refusal]
    Gate -->|insufficient evidence| Response
    Auth --> SQLite[SQLite users and metadata]
    Result --> SQLite
  end
  Eval[Planned reviewed evaluation set + experiments] -.-> Retrieve
  Eval -.-> Response
```

## Current interfaces

- `Settings`: validated `.env`/environment configuration; three/four subject scope and alias resolution (`normalize_subject`).
- `DocumentTags`: subject, optional unit/year, one allowed document type.
- Extractors: bytes + settings → `SourcePage` list + warnings. Pages distinguish
  `pdf_page` from `docx_logical` and `native` from `ocr` extraction; DOCX excludes deleted revisions (`w:del`), textboxes, and compatibility fallbacks.
- `chunk_pages`: pages + tags + identity/settings → `Chunk` list. Windows preserve
  page/section boundaries; metadata includes file, subject, unit, type, year, page,
  page kind, extraction method, and topic.
- `ingest_document` and `IndexPipeline`: file + tags + settings → `IngestionResult`,
  using the atomic local cache, persistent embedding cache, Qdrant vector storage,
  and SQLite manifests (`replacement_key`).
- Hybrid retrieval (`RetrievalService`): filtered Qdrant cosine search + thread-safe
  `BM25Retriever` with lexical coverage gating + Cormack RRF + optional `TermOverlapReranker`.
- Grounded generation (`GroundedGenerationService` + `LLMClient`): validates `cited_chunk_ids`
  against retrieved chunks, enforces exact refusal (`Not found in the provided sources`)
  when evidence is insufficient or citations fail, and wraps chunks with delimiter sanitization.
- FastAPI HTTP API: `GET /health` (liveness), `GET /ready` (local SQLite/Qdrant/JWT config
  readiness), `GET /subjects`, `POST /auth/login` (Argon2id + HS256 JWT), `POST /ask`
  (student/admin), and `POST /ingest` (admin only, async threadpool offload, pooled Qdrant
  + automatic BM25 refresh).
- React + Vite frontend (`frontend/`): sessionStorage JWT auth, student query interface with
  provenance citations, and admin document upload panel.

## Later stages

After core acceptance, derive PYQ topic/unit counts from tagged PYQ documents and
generate practice material only from retrieved evidence. Keep analytical counts
and generated questions distinct, and cite supporting sources. The baseline
comparison belongs to the evaluation/demo workflow, not normal student answers.

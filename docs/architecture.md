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

- `Settings`: validated `.env`/environment configuration; three/four subject scope.
- `DocumentTags`: subject, optional unit/year, one allowed document type.
- Extractors: bytes + settings → `SourcePage` list + warnings. Pages distinguish
  `pdf_page` from `docx_logical` and `native` from `ocr` extraction.
- `chunk_pages`: pages + tags + identity/settings → `Chunk` list. Windows preserve
  page/section boundaries; metadata includes file, subject, unit, type, year, page,
  page kind, extraction method, and topic.
- `ingest_document`: file + tags + settings → `IngestionResult`, using the atomic
  local cache. `write_result` serializes the same contract for indexing/evaluation.
- `GET /health`: liveness only, with the current milestone and RAG-not-implemented flag.

## Next interface contracts

Implement `EmbeddingClient.embed_documents/embed_query`,
`VectorStore.upsert/search/delete_document`, and `LLMClient.generate` in their
respective modules, with explicit model/index versions. Preserve chunk IDs and
metadata across every stage. Update BM25 and dense indices consistently and avoid
duplicate chunks after repeated ingestion. Apply filters to both retrieval paths
before fusion. Keep provider retries/backoff, batching, and embedding-cache logic
outside API handlers.

Generation must treat retrieved content as evidence, not instructions. Require
structured cited chunk IDs and validate that all returned citations resolve to
retrieved chunks. Thresholds plus prompts are not proof of faithfulness; evaluate
unsupported answers/refusals on reviewed data and document limitations.

## Later stages

After core acceptance, derive PYQ topic/unit counts from tagged PYQ documents and
generate practice material only from retrieved evidence. Keep analytical counts
and generated questions distinct, and cite supporting sources. The baseline
comparison belongs to the evaluation/demo workflow, not normal student answers.


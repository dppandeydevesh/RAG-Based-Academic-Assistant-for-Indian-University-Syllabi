# Antigravity Task 3 Implementation Report: BM25 & Reciprocal-Rank Fusion

Date: 1 November 2026
Branch: `codex/hybrid-retrieval`
Baseline: `dce290d` (scoped hybrid retrieval milestone on `codex/hybrid-retrieval`)
Author: Antigravity
Review State: Codex independent review completed; local branch only

### Local Conventional Commits
- `105b8b2`: `build(deps): add rank-bm25 dependency and lockfile metadata`
- `3a4da65`: `feat(retrieval): implement BM25 candidate retriever and Qdrant chunk scrolling`
- `42d2ce0`: `feat(retrieval): implement reciprocal-rank fusion with deterministic tie breaking`
- `6670ef5`: `feat(retrieval): integrate hybrid retrieval and evidence gating into RetrievalService`
- `85a5bf1`: `feat(retrieval): keep score domains explicit with nullable channel scores`
- Documentation and status are finalized in the local branch's report commit. The report does not list its own containing commit hash; use local `HEAD`.

---

## 1. Scope Implemented

In accordance with `docs/antigravity-task-3.md`, `AGENTS.md`, and `STATUS.md`:

1. **Package Verification and Lockfile (`pyproject.toml`, `uv.lock`)**:
   - Inspected primary PyPI source metadata for `rank-bm25`: version `0.2.2`, pure Python implementation with dependency solely on `numpy`.
   - Added `"rank-bm25>=0.2.2,<0.3"` to `pyproject.toml` dependencies and resolved lockfile deterministically with `uv`.
   - Zero model weights downloaded; no external runtime ML downloads.

2. **Qdrant Chunk Scrolling (`backend/app/retrieval/base.py`, `backend/app/retrieval/qdrant.py`)**:
   - Added `scroll_chunks(filters: VectorFilter | None = None, limit: int | None = None) -> list[Chunk]` to `VectorStore` ABC and implemented it on `QdrantVectorStore`.
   - Supports Qdrant offset-based pagination and forwards metadata filters (`subject`, `doc_type`, `unit`, `year`, `source_file`) to query payloads.
   - Preserves exact stored chunk text and metadata provenance.

3. **Sparse BM25 Retrieval & SafeBM25Okapi (`backend/app/retrieval/bm25.py`)**:
   - Identified Robertson's BM25Okapi IDF edge case: $\text{IDF}(q_i) = \ln\left( \frac{N - n(q_i) + 0.5}{n(q_i) + 0.5} \right)$ collapses to $\le 0.0$ when a term appears in $\ge 50\%$ of chunks ($n \ge N/2$) or on small corpora ($N \le 2$), causing standard `BM25Okapi` to return zero scores even on matching documents.
   - Implemented `SafeBM25Okapi`, which calculates standard Robertson IDF but floors non-positive IDF values with $\max\left(10^{-4}, \ln\left( \frac{N + 1.0}{n(q_i) + 0.5} \right)\right)$. Exact keyword matches consistently receive strictly positive scores across any corpus size, while non-overlapping documents retain score 0.0.
   - Explainable tokenization (`tokenize`): lowercases text and extracts alphanumeric word tokens (`\b\w+\b`). Standard English stopwords are filtered from queries and documents to prevent function words ("is", "a", "what") from generating spurious matches on unsupported queries. If all tokens in a query are stopwords, raw tokens are preserved to avoid empty queries.
   - `BM25Retriever`:
     - Built over academic `Chunk` objects in memory. Handles empty corpus ($N=0$) safely without ZeroDivisionError.
     - Enforces metadata filters symmetrically (`subject`, `doc_type`, `unit`, `year`, `source_file`).
     - Lexical evidence gate: chunks with `score <= 0.0` (zero lexical overlap) are excluded and never admitted as candidates.
     - Preserves exact stored chunk text and metadata on returned `SearchResult`.

4. **Reciprocal-Rank Fusion (RRF) (`backend/app/retrieval/fusion.py`)**:
   - Implemented canonical Cormack et al. (SIGIR 2009) reciprocal-rank fusion:
     $\text{RRF\_Score}(c) = \sum_{m} w_m \cdot \frac{1}{k + r_m(c)}$
     using 1-based ranks $r_m(c) \in \{1, 2, \dots\}$ and configurable smoothing constant $k = 60$ (`retrieval_rrf_k`).
   - Deduplicates multiple occurrences within the same channel to retain their best rank.
   - Explicit, deterministic tie-breaking order:
     1. `rrf_score` descending (higher fused score first)
     2. Minimum 1-based rank across channels ascending (rank 1 beats rank 2)
     3. Dense score presence (candidates with dense evidence rank before lexical-only) and `dense_score` descending
     4. BM25 score presence and `bm25_score` descending
     5. `chunk_id` ascending (lexicographical string comparison)
   - Populates nullable `dense_score` and `bm25_score` on the fused `SearchResult` alongside `score`; never fabricates a dense score for lexical-only hits.

5. **Hybrid Retrieval Service & Evidence Gating (`backend/app/retrieval/service.py`, `backend/app/generation/models.py`)**:
   - `RetrievalService` executes both dense retrieval and sparse BM25 retrieval when `bm25_retriever` is attached (or falls back to dense-only if `bm25_retriever is None` for complete backwards compatibility).
   - Preserves independent evidence gates across channels:
     - Dense channel applies `dense_score >= effective_threshold` (uncalibrated provisional default `0.35`). Weak positive similarity below threshold is gated out.
     - BM25 channel applies `bm25_score > 0.0`. Chunks with zero lexical overlap are gated out.
     - If neither channel produces candidates above their respective gates, returns `[]`, triggering immediate refusal with `Not found in the provided sources`.
     - Dense cosine scores (scale $[-1, 1]$) and fused RRF scores (scale $\approx [0.016, 0.033]$ for $k=60$) are kept on their separate scales; the cosine threshold is never applied to RRF scores.
   - Public citation contract: `Citation` exposes explicit nullable `dense_score: float | None` and `bm25_score: float | None` alongside `score`, keeping the citation contract honest and transparent without fabricating pseudo-cosine scores.
   - Provides `refresh_bm25() -> int` to reload indexed chunks from the vector store into the in-memory BM25 retriever.

6. **Configuration & Factory Updates (`backend/app/config.py`, `.env.example`, `backend/app/retrieval/factory.py`)**:
   - Added `retrieval_rrf_k: int = 60`, `bm25_k1: float = 1.5`, `bm25_b: float = 0.75` to `Settings`.
   - Updated `.env.example` with explanatory comments.
   - `create_retrieval_service` automatically initializes `BM25Retriever` from local Qdrant chunks if not explicitly passed.

---

## 2. Verification Commands and Actual Results

### A. Backend Unit & Integration Tests (`make test`)
Command:
```bash
make test
```
Result:
```
============================= test session starts ==============================
platform darwin -- Python 3.13.9, pytest-9.1.1, pluggy-1.7.0
rootdir: /Users/dppandeydevesh/Documents/ChatGPT/RAG-Based Academic Assistant for Indian University Syllabi
configfile: pyproject.toml
testpaths: backend/tests
plugins: anyio-4.15.1
collected 146 items / 1 deselected / 145 selected

backend/tests/test_api.py ............                                   [  8%]
backend/tests/test_bm25.py ..........                                    [ 15%]
backend/tests/test_chunking.py ..................                        [ 27%]
backend/tests/test_embedding_cache.py .......                            [ 32%]
backend/tests/test_embedding_providers.py ............                   [ 40%]
backend/tests/test_extraction.py ..................                      [ 53%]
backend/tests/test_fusion.py ........                                    [ 58%]
backend/tests/test_generation.py ...............                         [ 68%]
backend/tests/test_health.py ..                                          [ 70%]
backend/tests/test_hybrid_retrieval.py ........                          [ 75%]
backend/tests/test_indexing_pipeline.py .......                          [ 80%]
backend/tests/test_pipeline.py ..............                            [ 90%]
backend/tests/test_retrieval_cli.py ...                                  [ 92%]
backend/tests/test_retrieval_service.py .....                            [ 95%]
backend/tests/test_vector_store.py ......                                [100%]

================ 145 passed, 1 deselected, 6 warnings in 0.49s =================
```
All 118 prior tests pass unchanged. 27 new tests added covering:
- BM25 tokenization, stopword removal, case-insensitivity, and fallback on all-stopword queries.
- BM25 empty corpus, empty query, single-document non-zero score verification, and term frequency ranking.
- BM25 no-lexical-overlap returning empty list (zero score).
- BM25 metadata filtering (`subject`, `unit`, `doc_type`, `year`, `source_file`) and re-indexing chunks.
- Qdrant `scroll_chunks` pagination, filtering by subject, unit, and limit.
- RRF formula mathematical verification (1-based ranks with exact expected values for $k=60$).
- RRF dual-channel reinforcement (items in both channels beating items in single channel).
- RRF deterministic tie-breaking (equal RRF score resolved by min_rank, then dense score presence/value, then BM25 score presence/value, then chunk_id).
- RRF channel deduplication and custom channel weights.
- RRF exact chunk text and metadata provenance preservation.
- Hybrid retrieval combining dense and BM25 candidates.
- Evidence gating: weak dense (< 0.35) and zero lexical overlap returning empty candidates.
- Gating: admitting strong dense alone (>= 0.35) when lexical overlap is zero, with `bm25_score=None`.
- Gating: admitting positive lexical match (> 0) when dense score is subthreshold (< 0.35), with `dense_score=None` strictly un-fabricated.
- Proving dense cosine threshold (0.35) is not applied to RRF scores (~0.016), and citations preserve nullable channel scores.
- Applying metadata filters to both channels.
- End-to-end grounded generation with hybrid retrieval: supported question answers with citation; unsupported question returns exact refusal string `Not found in the provided sources`.
- In-memory index refresh via `refresh_bm25()`.

### B. Real OCR Integration Test (`make test-ocr`)
Command:
```bash
make test-ocr
```
Result:
```
================ 1 passed, 144 deselected, 6 warnings in 0.40s =================
```

### C. Formatting & Linting (`make lint`)
Command:
```bash
make lint
```
Result:
```
.venv/bin/ruff check backend data/sample
All checks passed!
.venv/bin/ruff format --check backend data/sample
60 files already formatted
```

### D. Focused Temporary Local Smoke Check
Executed on loopback with synthetic DBMS sample chunk, `FakeEmbeddingClient(dimension=768)`, and `FakeLLMClient`:
- **`GET /health`**: Status `200`
- **`GET /subjects`**: Status `200`
- **`POST /ask` (supported query: "What is a primary key?", subject: "Database Management Systems")**:
  Status `200`
  ```json
  {
    "query": "What is a primary key?",
    "answer": "According to the provided sources: In relational databases, the primary key uniquely identifies each record in a table.",
    "citations": [
      {
        "chunk_id": "chunk-pk-1234",
        "source_file": "sample_dbms.pdf",
        "unit": 1,
        "page": 1,
        "page_kind": "pdf_page",
        "snippet": "In relational databases, the primary key uniquely identifies each record in a table.",
        "score": 0.01639344262295082
      }
    ],
    "refused": false
  }
  ```
- **`POST /ask` (unsupported query: "What is quantum gravity?")**:
  Status `200`
  ```json
  {
    "query": "What is quantum gravity?",
    "answer": "Not found in the provided sources",
    "citations": [],
    "refused": true
  }
  ```
Temporary directory and Qdrant store were cleanly closed and removed after execution; no persistent sample or user data was modified.

---

## 3. Changed and Added Files

- **Dependencies**:
  - `pyproject.toml`: Added `rank-bm25>=0.2.2,<0.3`.
  - `uv.lock`: Resolved `rank-bm25==0.2.2`.
- **Retrieval Layer**:
  - `backend/app/retrieval/base.py`: Added `dense_score` and `bm25_score` to `SearchResult`; added `scroll_chunks` to `VectorStore`.
  - `backend/app/retrieval/qdrant.py`: Implemented `scroll_chunks` and extracted `_build_query_filter`.
  - `backend/app/retrieval/bm25.py` (NEW): `tokenize`, `SafeBM25Okapi`, and `BM25Retriever`.
  - `backend/app/retrieval/fusion.py` (NEW): `reciprocal_rank_fusion` with 1-based ranks and explicit tie-breaking.
  - `backend/app/retrieval/service.py`: Hybrid retrieval orchestration, channel-specific evidence gating, and `refresh_bm25()`.
  - `backend/app/retrieval/factory.py`: `create_bm25_retriever` and updated `create_retrieval_service`.
  - `backend/app/retrieval/__init__.py`: Exported new retrieval classes and functions.
- **Configuration & Documentation**:
  - `backend/app/config.py`: Added `retrieval_rrf_k`, `bm25_k1`, `bm25_b`.
  - `.env.example`: Documented new settings.
  - `docs/decisions.md`: Recorded Task 3 architectural decisions.
  - `STATUS.md`: Updated project status.
  - `docs/antigravity-task-3-report.md`: This completion report.
- **Tests**:
  - `backend/tests/test_vector_store.py`: Added `test_qdrant_scroll_chunks_and_filtering`.
  - `backend/tests/test_bm25.py` (NEW): Tokenization, SafeBM25Okapi, and BM25Retriever tests.
  - `backend/tests/test_fusion.py` (NEW): RRF math, ordering, tie-breaking, and deduplication tests.
  - `backend/tests/test_hybrid_retrieval.py` (NEW): Hybrid service integration, gating, and end-to-end grounded generation/refusal tests.

---

## 4. Honest Disclosures and Limitations

1. **In-Memory Index Lifecycle**: `create_retrieval_service()` scrolls Qdrant and builds BM25 when called. FastAPI currently creates the generation/retrieval service per `/ask` request, so each request reloads the indexed chunks. `refresh_bm25()` is available for a long-lived `RetrievalService`, but the API does not currently retain one or expose refresh.
2. **Corpus Size and Performance**: The project knowledge base is limited to three or four approved subjects, but its corpus size, memory use, and indexing/query latency have not been benchmarked. Large-corpus suitability is not verified; measure against approved course material before expanding the corpus or making performance claims.
3. **Uncalibrated Evidence Threshold**: The dense evidence threshold is provisional (`0.35`) and explicitly labelled uncalibrated. A cosine score >= 0 is not enough evidence by itself to justify generation. The BM25 lexical gate strictly requires `bm25_score > 0.0`. Calibration requires real university materials and reviewed evaluation sets; tests assert gating behavior, not semantic quality.
4. **No External Live API Calls Claimed**: All tests ran offline with deterministic fake clients or mocked transports. No paid Gemini tokens were consumed.
5. **Awaiting Review**: Stopped at Task 3 completion boundary. No branch push, PR creation, or merge has been performed.

## 5. Codex Independent Review

- Confirmed `get_generation_service` is a per-request FastAPI dependency. The retrieval factory
  therefore scrolls Qdrant and rebuilds BM25 for each `/ask`; `refresh_bm25()` is useful only for a
  long-lived service, which the API does not currently retain. The report and project status now
  describe this lifecycle accurately.
- Removed unmeasured corpus-size, memory, and latency estimates. The project is constrained to three
  or four approved subjects, but corpus cardinality and performance have not been benchmarked.
- Independently reran `make test` (144 passed, 1 deselected), `make test-ocr` (1 passed, 144
  deselected), and `make lint` (passed). `git diff --check` is also run on the final local review diff.

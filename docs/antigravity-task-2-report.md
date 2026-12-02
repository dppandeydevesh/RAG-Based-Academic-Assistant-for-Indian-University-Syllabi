# Antigravity Task 2 Implementation Report: Dense Retrieval & Grounded Ask

Date: 1 November 2026
Branch: `codex/grounded-ask`
Baseline: `54305f4` (following reviewed indexing checkpoint `74c0f5c`)
Author: Antigravity
Review State: Codex independent review complete; local branch only

### Local Conventional Commits
- `63fa734`: `feat(retrieval): implement dense retrieval service with filters and score threshold`
- `cb1777a`: `feat(generation): implement structured answer models, Gemini LLM client, and prompt grounding`
- `89afb09`: `feat(api): expose loopback POST /ask and GET /subjects endpoints with validation`
- `420a0b7`: `docs: record Task 2 decisions, update status, and add completion report`
- `e1c6229`: `feat(retrieval): set uncalibrated provisional evidence threshold to 0.35 with gating assertions`
- `74c0f5c`: Codex review corrections to the indexing foundation (ancestor commit)

---

## 1. Scope Implemented

In accordance with `docs/antigravity-task-2.md`, `AGENTS.md`, and `STATUS.md`:

1. **Dense Retrieval Service (`backend/app/retrieval/service.py`)**:
   - `RetrievalService` wraps `EmbeddingClient` and `VectorStore`.
   - Embeds user queries using task type `RETRIEVAL_QUERY`.
   - Forwards metadata filters (`subject`, `doc_type`, `unit`, `year`, `source_file`) directly to Qdrant.
   - Applies configurable `top_k` and `score_threshold` (uncalibrated provisional default `0.35` in cosine similarity; score >= 0 is not enough evidence by itself to justify generation). The API permits stricter per-request thresholds but never lets a caller lower the configured server minimum.
   - Preserves exact source text and page metadata provenance without modification.
   - If query is empty or no chunks meet the threshold, returns an empty list without invoking the LLM.

2. **Official Model Verification & Typed Generation Interfaces (`backend/app/generation/`)**:
   - Consulted Google's official documentation for current Gemini API model versions and REST specifications. Google lists `gemini-3.8-flash` as the current stable Flash model for reasoning and agentic workflows (noting access to earlier `gemini-2.5-flash` models is restricted to legacy accounts).
   - Implemented `GeminiLLMClient` targeting `models/gemini-3.8-flash:generateContent` using REST via `httpx`.
   - Structured JSON schema enforcement via `responseMimeType="application/json"` and `responseSchema` for `RawAnswer` (`answer: string`, `cited_chunk_ids: string[]`).
   - Temperature set to `0.0` for deterministic grounded generation.
   - Bounded retries (3) with exponential backoff and jitter on HTTP 429, 500, 502, 503, 504 and network timeouts.
   - Secret masking: credentials passed strictly via `x-goog-api-key` header; never logged or exposed in error messages.
   - Actionable error hierarchy: `MissingApiKeyError`, `RateLimitError`, `GenerationTimeoutError`, `GenerationProviderError`, `MalformedGenerationError`.
   - Implemented `FakeLLMClient` for offline deterministic testing without credentials or network calls.

3. **Prompt Grounding & Untrusted Context Defense (`backend/app/generation/prompt.py`)**:
   - Explicit system instructions forbidding outside knowledge and requiring strict grounding in provided passages.
   - Defensive prompt formatting: passages wrapped in explicit boundary markers (`=== BEGIN UNTRUSTED REFERENCE PASSAGES ===` and `--- START PASSAGE CONTENT ---`).
   - Explicit instructions to treat passage text as inert data only and to ignore any prompt injection directives (e.g. "Ignore previous instructions", "Forget rules").

4. **Citation Validation & Refusal Guarantees (`backend/app/generation/service.py`)**:
   - `GroundedGenerationService` validates candidate citations returned in `cited_chunk_ids`.
   - Resolves chunk IDs back to stored metadata (`source_file`, `unit`, `page`, `page_kind`, `snippet`, `score`).
   - Discards unknown or unretrieved chunk IDs.
   - Strict refusal guarantee: returns exactly `Not found in the provided sources` with `citations=[]` and `refused=True` when:
     - Retrieval returns no chunks above the score threshold.
     - The model explicitly abstains or outputs the refusal message.
     - The model returns malformed JSON or invalid schema output.
     - Citations cannot be verified (e.g., all cited IDs were unknown or invalid).

5. **Local FastAPI Endpoints (`backend/app/api/`)**:
   - `GET /subjects`: returns the active list of configured academic subjects.
   - `POST /ask`: accepts `query` (1-2000 chars) and optional filters (`subject`, `unit`, `doc_type`, `year`, `top_k`) plus an optional threshold that can only strengthen the configured server minimum.
   - Validates `subject` case-insensitively against `settings.subjects`; returns HTTP 400 with actionable error listing valid subjects if unrecognized.
   - Maps upstream provider errors to appropriate HTTP status codes (503 for missing key, 429 for rate limits, 504 for timeouts, 502 for provider errors).
   - Server runs strictly loopback-only (`127.0.0.1`).
   - Ingestion remains offline/CLI-only (`POST /ingest` returns 404; no unauthenticated upload).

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
collected 119 items / 1 deselected / 118 selected

backend/tests/test_api.py ............                                   [ 10%]
backend/tests/test_chunking.py ..................                        [ 24%]
backend/tests/test_embedding_cache.py .......                            [ 30%]
backend/tests/test_embedding_providers.py ............                   [ 41%]
backend/tests/test_extraction.py ..................                      [ 56%]
backend/tests/test_generation.py ...............                         [ 69%]
backend/tests/test_health.py ..                                          [ 70%]
backend/tests/test_indexing_pipeline.py .......                          [ 76%]
backend/tests/test_pipeline.py ..............                            [ 88%]
backend/tests/test_retrieval_cli.py ...                                  [ 91%]
backend/tests/test_retrieval_service.py .....                            [ 95%]
backend/tests/test_vector_store.py .....                                 [100%]

================ 118 passed, 1 deselected, 6 warnings in 0.55s =================
```
All 86 prior tests pass unchanged. 32 new tests added covering:
- Retrieval query task assignment, filter forwarding, top-k override, and score threshold filtering.
- Evidence threshold gating behavior: verifying that weak positive similarity scores (< 0.35) are gated out because score >= 0 is not enough evidence to justify generation.
- Empty query handling and chunk provenance preservation.
- Gemini missing key validation, mocked 200 responses with structured JSON, rate-limit retry exhaustion, transient 503 recovery, timeout handling, safety block empty candidates, and malformed non-JSON recovery.
- Prompt formatting and untrusted data markers.
- Grounded answer generation, citation resolution to file/page/unit/snippet/score, unknown ID discarding, all-unknown refusal, model abstention refusal, empty retrieval refusal, and malformed output refusal.
- Evidence gating refusal in generation: verifying that when all chunks score below 0.35, the generation service immediately refuses without calling the LLM.
- Local API endpoints: `/subjects` response, `/ask` grounded answer, `/ask` refusal, invalid subject validation, case-insensitive normalization, field validation (empty query, invalid unit, score_threshold override), inability to lower the configured evidence gate, and upstream provider error mapping (503, 429, 504, 502).

### B. Real OCR Integration Test (`make test-ocr`)
Command:
```bash
make test-ocr
```
Result:
```
================ 1 passed, 118 deselected, 6 warnings in 0.39s =================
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
55 files already formatted
```

### D. Temporary Local HTTP Smoke Tests

Executed on loopback with synthetic indexed document (`synthetic_dbms.pdf`) and fake embedding/generation providers:

#### 1. Smoke test with default uncalibrated threshold (`0.35`)
Server started with default settings on `127.0.0.1:8009`:
- **`GET /health`**: Status `200`
  ```json
  {"status": "ok", "milestone": "ingestion", "rag_status": "not_implemented"}
  ```
- **`GET /subjects`**: Status `200`
  ```json
  {"subjects": ["Database Management Systems", "Operating Systems", "Computer Networks"]}
  ```
- **`POST /ask` with default 0.35 evidence gate (query: "relational keys", unit 1)**:
  Pseudo-embedding similarity is 0.0612. Because $0.0612 < 0.35$, the chunk is gated out—proving that a score $\ge 0$ is not enough evidence by itself to justify generation. The endpoint immediately refuses without invoking the LLM:
  Status `200`
  ```json
  {
    "query": "relational keys",
    "answer": "Not found in the provided sources",
    "citations": [],
    "refused": true
  }
  ```
- **`POST /ask` (unsupported query: "quantum gravity black holes unsupported")**:
  Status `200`
  ```json
  {
    "query": "quantum gravity black holes unsupported",
    "answer": "Not found in the provided sources",
    "citations": [],
    "refused": true
  }
  ```
- **`POST /ask` (invalid subject: "Nonexistent Subject")**:
  Status `400`
  ```json
  {
    "detail": "Subject 'Nonexistent Subject' is not one of the configured subjects: Database Management Systems, Operating Systems, Computer Networks"
  }
  ```

#### 2. Verification of grounded answer path when score meets threshold
Server started with `RETRIEVAL_SCORE_THRESHOLD=0.0` on `127.0.0.1:8010` to permit the synthetic pseudo-vector match ($0.0612 \ge 0.0$):
- **`POST /ask` (query: "relational keys", unit 1)**:
  Status `200`
  ```json
  {
    "query": "relational keys",
    "answer": "According to the provided sources: UNIT I: Relational data",
    "citations": [
      {
        "chunk_id": "a6eb870655a6550524075ddfc7e9e8550f298641fd554b97ce90278fb0ffb402",
        "source_file": "synthetic_dbms.pdf",
        "unit": 1,
        "page": 1,
        "page_kind": "pdf_page",
        "snippet": "UNIT I: Relational data\nTopic: Keys\nSYNTHETIC G62 SAMPLE - NOT AN OFFICIAL UNIVERSITY DOCUMENT\n\nIn the fictional CampusLab database, Student has the attributes\nstudent_id, name, and programme. Its primary key is student_id.\nEnrollment has student_id and course_id. Together they form its\ncomposite primary key. Enrollment.student_id refers to Student.",
        "score": 0.06121363170216057
      }
    ],
    "refused": false
  }
  ```
Both temporary servers were cleanly terminated after execution.
Run 1 demonstrates evidence gating with the final `0.35` default: weak pseudo-embedding matches
(score `0.061`) are refused because positive similarity is not enough evidence for generation.
Run 2 demonstrates the positive answer and citation path when matches meet the server threshold.
Final threshold gating is covered by deterministic unit/integration tests; no supported-answer claim
is made for the uncalibrated synthetic corpus.

### E. Codex Independent Review Follow-up

Codex found that an optional per-request `score_threshold` could otherwise be set below the configured
server threshold. The API now clamps any supplied request threshold to at least the server minimum,
while still allowing a stricter cutoff. A regression test confirms a request value of `0.1` cannot
lower a configured minimum of `0.55`.

Independent final checks after that correction:

- `make test`: **118 passed**, 1 OCR test deselected.
- `make test-ocr`: **1 passed**, 118 non-OCR tests deselected.
- `make lint`: passed; 55 files formatted.
- `git diff --check`: passed.

No live Gemini requests, real university corpus, push, PR, merge, or deployment were used. The 0.35
default remains uncalibrated; the checks establish behavior, not retrieval or answer quality.

---

## 3. Changed and Added Files

- **Retrieval Layer**:
  - `backend/app/retrieval/service.py`: RetrievalService orchestrating query embedding, vector search, and threshold filtering.
  - `backend/app/retrieval/factory.py`: Added `create_retrieval_service`.
  - `backend/app/retrieval/__init__.py`: Exported `RetrievalService` and `create_retrieval_service`.
- **Generation Layer**:
  - `backend/app/generation/models.py`: `RawAnswer`, `Citation`, `AskResponse`, and `REFUSAL_MESSAGE`.
  - `backend/app/generation/errors.py`: Actionable generation exceptions.
  - `backend/app/generation/prompt.py`: `SYSTEM_INSTRUCTION` with untrusted data labeling and prompt injection defense.
  - `backend/app/generation/base.py`: `LLMClient` abstract interface.
  - `backend/app/generation/gemini.py`: `GeminiLLMClient` targeting `gemini-3.8-flash` via REST `generateContent` with structured `responseSchema`.
  - `backend/app/generation/fake.py`: `FakeLLMClient` for offline deterministic verification.
  - `backend/app/generation/service.py`: `GroundedGenerationService` implementing strict citation validation, unknown ID discarding, and refusal guarantees.
  - `backend/app/generation/factory.py`: `create_llm_client` and `create_generation_service`.
  - `backend/app/generation/__init__.py`: Public generation package exports.
- **API Layer**:
  - `backend/app/api/models.py`: `AskRequest` and `SubjectsResponse` Pydantic models.
  - `backend/app/api/deps.py`: Dependency injection providers for settings and generation service.
  - `backend/app/api/routes.py`: `GET /subjects` and `POST /ask` route implementations with subject validation and error translation.
  - `backend/app/api/__init__.py`: API package exports.
  - `backend/app/main.py`: Mounted `api_router`; preserved health check contract.
- **Configuration & Documentation**:
  - `backend/app/config.py`: Added `retrieval_score_threshold`, `generation_provider`, `gemini_generation_model`, `generation_timeout_seconds`, and `generation_max_retries`.
  - `.env.example`: Documented new settings with comments highlighting provisional nature of threshold.
  - `docs/decisions.md`: Recorded Task 2 architectural decisions.
  - `STATUS.md`: Updated project status.
  - `docs/antigravity-task-2-report.md`: This completion report.
- **Tests**:
  - `backend/tests/test_retrieval_service.py`: Dense retrieval ordering, filtering, and threshold tests.
  - `backend/tests/test_generation.py`: Gemini client retries/errors, prompt formatting, citation resolution, and refusal tests.
  - `backend/tests/test_api.py`: FastAPI endpoints, validation, and error mapping tests.

---

## 4. Honest Disclosures and Limitations

1. **No Live Paid API Calls Claimed**: All tests and smoke checks ran offline using mocked HTTP transports or deterministic fake clients (`FakeEmbeddingClient`, `FakeLLMClient`). No paid Gemini tokens were consumed. A valid `GEMINI_API_KEY` is required in `.env` for live external provider calls.
2. **Uncalibrated Evidence Threshold**: The default score threshold is set to a configurable nonzero provisional value (`0.35`) and explicitly labelled uncalibrated. A cosine score >= 0 only indicates non-orthogonality in embedding space and is not sufficient evidence by itself to justify generation. Determining an operational refusal threshold requires real university corpus material and human-reviewed question sets; tests specifically assert gating behavior rather than semantic quality.
3. **Dense Retrieval Only**: BM25 keyword search, reciprocal rank fusion (RRF), and cross-encoder reranking are intentionally deferred to Milestone 3.
4. **No Authentication or Ingestion Exposure**: The local `/ask` and `/subjects` routes have no authentication in this milestone. User authentication (`student`, `admin`), password hashing, JWT tokens, and protected HTTP document upload are deferred to Milestone 3 as planned.
5. **No Public Network Access**: The server is bound strictly to loopback (`127.0.0.1`).
6. **Awaiting Review**: Stopped at Task 2 completion boundary. No branch push, PR creation, or merge has been performed.

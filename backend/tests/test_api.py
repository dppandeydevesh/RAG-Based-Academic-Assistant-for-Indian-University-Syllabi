"""Tests for local FastAPI endpoints: /subjects, /ask, and error handling."""

from unittest.mock import MagicMock

import pytest
from app.api.deps import get_generation_service, get_settings
from app.auth.deps import require_student_or_admin
from app.auth.models import AuthenticatedUser, UserRole
from app.config import Settings
from app.generation.errors import (
    GenerationProviderError,
    GenerationTimeoutError,
    MissingApiKeyError,
    RateLimitError,
)
from app.generation.fake import FakeLLMClient
from app.generation.models import REFUSAL_MESSAGE, AskResponse, RawAnswer
from app.generation.service import GroundedGenerationService
from app.ingestion.models import ChunkMetadata, DocumentType
from app.main import app
from app.retrieval.base import SearchResult
from app.retrieval.fake import FakeEmbeddingClient
from app.retrieval.service import RetrievalService
from fastapi.testclient import TestClient


def _sample_search_result(chunk_id: str, text: str) -> SearchResult:
    return SearchResult(
        chunk_id=chunk_id,
        document_id="doc-1",
        score=0.9,
        text=text,
        metadata=ChunkMetadata(
            source_file="sample.pdf",
            page=1,
            page_kind="pdf_page",
            extraction="native",
            subject="Soft Computing",
            doc_type=DocumentType.NOTES,
            unit=1,
            year=2026,
            topic="Schema",
        ),
    )


@pytest.fixture
def mock_service():
    mock_retrieval = RetrievalService(
        embedding_client=FakeEmbeddingClient(dimension=16),
        vector_store=None,  # Not used because retrieve is mocked
    )
    mock_retrieval.retrieve = lambda query, **kwargs: [
        _sample_search_result("chk-1", "Primary key constraint ensures entity integrity.")
    ]

    fake_llm = FakeLLMClient(
        canned_answers={
            "What is a primary key?": RawAnswer(
                answer="A primary key ensures entity integrity by uniquely identifying rows.",
                cited_chunk_ids=["chk-1"],
            ),
            "What is quantum entanglement?": RawAnswer(
                answer=REFUSAL_MESSAGE,
                cited_chunk_ids=[],
            ),
        }
    )

    return GroundedGenerationService(
        retrieval_service=mock_retrieval,
        llm_client=fake_llm,
    )


@pytest.fixture(autouse=True)
def default_auth_override():
    app.dependency_overrides[require_student_or_admin] = lambda: AuthenticatedUser(
        username="test_student",
        role=UserRole.STUDENT,
    )
    yield
    app.dependency_overrides.pop(require_student_or_admin, None)


@pytest.fixture
def client(mock_service):
    app.dependency_overrides[get_generation_service] = lambda: mock_service
    test_client = TestClient(app)
    yield test_client
    app.dependency_overrides.pop(get_generation_service, None)


def test_post_ask_unauthenticated_returns_401(mock_service):
    # Remove auth override to verify default route protection
    app.dependency_overrides.pop(require_student_or_admin, None)
    app.dependency_overrides[get_generation_service] = lambda: mock_service
    try:
        client = TestClient(app)
        response = client.post(
            "/ask",
            json={"query": "What is a primary key?"},
        )
        assert response.status_code == 401
        assert "Missing authentication credentials" in response.json()["detail"]
    finally:
        app.dependency_overrides.pop(get_generation_service, None)


def test_get_subjects(client):
    response = client.get("/subjects")
    assert response.status_code == 200
    data = response.json()
    assert "subjects" in data
    assert "Soft Computing" in data["subjects"]
    assert "Agile Software Development" in data["subjects"]
    assert "Industrial Management" in data["subjects"]
    assert "Cryptography" in data["subjects"]


def test_post_ask_successful_grounded_answer(client):
    response = client.post(
        "/ask",
        json={
            "query": "What is a primary key?",
            "subject": "Soft Computing",
            "unit": 1,
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["refused"] is False
    assert "entity integrity" in data["answer"]
    assert len(data["citations"]) == 1
    cit = data["citations"][0]
    assert cit["chunk_id"] == "chk-1"
    assert cit["source_file"] == "sample.pdf"
    assert cit["page"] == 1
    assert cit["unit"] == 1
    assert cit["doc_type"] == DocumentType.NOTES.value
    assert cit["year"] == 2026
    assert cit["page_kind"] == "pdf_page"
    assert "entity integrity" in cit["snippet"]


def test_post_ask_separates_answer_sources_from_pyq_sources(mock_service):
    mock_service.answer = MagicMock(
        return_value=AskResponse(
            query="What is a primary key?",
            answer="A primary key uniquely identifies rows.",
            refused=False,
        )
    )
    app.dependency_overrides[get_generation_service] = lambda: mock_service
    try:
        response = TestClient(app).post(
            "/ask",
            json={"query": "What is a primary key?", "subject": "Soft Computing"},
        )
        assert response.status_code == 200
        filters = mock_service.answer.call_args.kwargs["filters"]
        pyq_filters = mock_service.answer.call_args.kwargs["pyq_filters"]
        assert filters.exclude_doc_types == (DocumentType.PYQ,)
        assert filters.doc_type is None
        assert pyq_filters.doc_type == DocumentType.PYQ
        assert response.json()["related_pyqs"] == []
    finally:
        app.dependency_overrides.pop(get_generation_service, None)


def test_post_ask_refusal(client):
    response = client.post(
        "/ask",
        json={"query": "What is quantum entanglement?"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["refused"] is True
    assert data["answer"] == REFUSAL_MESSAGE
    assert data["citations"] == []


def test_post_ask_invalid_subject_validation(client):
    response = client.post(
        "/ask",
        json={"query": "What is normalization?", "subject": "Invalid Nonexistent Subject"},
    )
    assert response.status_code == 400
    assert "not one of the configured subjects" in response.json()["detail"]


def test_post_ask_case_insensitive_subject_normalization(client):
    response = client.post(
        "/ask",
        json={
            "query": "What is a primary key?",
            "subject": "soft computing",  # lowercase
        },
    )
    assert response.status_code == 200
    assert response.json()["refused"] is False


def test_post_ask_cannot_lower_configured_evidence_threshold():
    mock_svc = MagicMock()
    mock_svc.answer.return_value = {
        "query": "What is a primary key?",
        "answer": REFUSAL_MESSAGE,
        "citations": [],
        "refused": True,
    }
    app.dependency_overrides[get_generation_service] = lambda: mock_svc
    app.dependency_overrides[get_settings] = lambda: Settings(retrieval_score_threshold=0.55)
    try:
        client = TestClient(app)
        response = client.post(
            "/ask",
            json={"query": "What is a primary key?", "score_threshold": 0.1},
        )
        assert response.status_code == 200
        assert mock_svc.answer.call_args.kwargs["score_threshold"] == 0.55
    finally:
        app.dependency_overrides.clear()


def test_post_ask_empty_query_validation(client):
    response = client.post("/ask", json={"query": ""})
    assert response.status_code == 422


def test_post_ask_invalid_unit_validation(client):
    response = client.post("/ask", json={"query": "Test", "unit": 105})
    assert response.status_code == 422


def test_post_ask_missing_api_key_error():
    mock_svc = MagicMock()
    mock_svc.answer.side_effect = MissingApiKeyError("No API key")
    app.dependency_overrides[get_generation_service] = lambda: mock_svc
    try:
        client = TestClient(app)
        response = client.post("/ask", json={"query": "Any question"})
        assert response.status_code == 503
        assert "Gemini API key is not configured" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_post_ask_rate_limit_error():
    mock_svc = MagicMock()
    mock_svc.answer.side_effect = RateLimitError("Rate limit")
    app.dependency_overrides[get_generation_service] = lambda: mock_svc
    try:
        client = TestClient(app)
        response = client.post("/ask", json={"query": "Any question"})
        assert response.status_code == 429
        assert "rate limit exceeded" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_post_ask_timeout_error():
    mock_svc = MagicMock()
    mock_svc.answer.side_effect = GenerationTimeoutError("Timed out")
    app.dependency_overrides[get_generation_service] = lambda: mock_svc
    try:
        client = TestClient(app)
        response = client.post("/ask", json={"query": "Any question"})
        assert response.status_code == 504
        assert "timed out" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_post_ask_upstream_provider_error():
    mock_svc = MagicMock()
    mock_svc.answer.side_effect = GenerationProviderError("500 Server error")
    app.dependency_overrides[get_generation_service] = lambda: mock_svc
    try:
        client = TestClient(app)
        response = client.post("/ask", json={"query": "Any question"})
        assert response.status_code == 502
        assert "provider encountered an error" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_post_ask_maps_retrieval_errors_and_attaches_security_headers():
    from app.retrieval.errors import (
        EmbeddingProviderError,
        EmbeddingTimeoutError,
        IndexIncompatibilityError,
    )
    from app.retrieval.errors import (
        MissingApiKeyError as RetrievalMissingApiKeyError,
    )
    from app.retrieval.errors import (
        RateLimitError as RetrievalRateLimitError,
    )

    cases = [
        (RetrievalMissingApiKeyError("missing"), 503),
        (RetrievalRateLimitError("429"), 429),
        (EmbeddingTimeoutError("timeout"), 504),
        (EmbeddingProviderError("bad upstream"), 502),
        (IndexIncompatibilityError("dim mismatch"), 503),
    ]
    for exc, expected_code in cases:
        mock_svc = MagicMock()
        mock_svc.answer.side_effect = exc
        app.dependency_overrides[get_generation_service] = lambda svc=mock_svc: svc
        try:
            response = TestClient(app).post("/ask", json={"query": "Test"})
            assert response.status_code == expected_code
            assert response.headers.get("X-Content-Type-Options") == "nosniff"
            assert response.headers.get("X-Frame-Options") == "DENY"
            assert response.headers.get("Cache-Control") == "no-store"
        finally:
            app.dependency_overrides.pop(get_generation_service, None)


def test_concurrent_and_sequential_ask_reuse_qdrant_lock_cleanly(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    from app.ingestion.models import Chunk
    from app.retrieval.base import EmbeddingTask
    from app.retrieval.fake import FakeEmbeddingClient
    from app.retrieval.qdrant import QdrantVectorStore

    real_settings = Settings(
        _env_file=None,
        qdrant_path=tmp_path / "qdrant",
        sqlite_path=tmp_path / "meta.sqlite3",
        embedding_cache_dir=tmp_path / "cache" / "emb",
        embedding_provider="fake",
        generation_provider="fake",
        gemini_embedding_dim=32,
        local_embedding_dim=32,
        retrieval_score_threshold=0.35,
    )
    embedder = FakeEmbeddingClient(dimension=32)
    store = QdrantVectorStore(path=real_settings.qdrant_path, dimension=32)
    sc_chunk = Chunk(
        id="sc-1",
        document_id="doc-sc",
        text="McCulloch-Pitts neuron computes weighted binary threshold.",
        token_count=7,
        metadata=ChunkMetadata(
            source_file="sc.pdf",
            page=1,
            page_kind="pdf_page",
            extraction="native",
            subject="Soft Computing",
            doc_type=DocumentType.NOTES,
            unit=1,
            year=2025,
        ),
    )
    stale_dbms = Chunk(
        id="dbms-1",
        document_id="doc-dbms",
        text="DBMS Boyce Codd normal form BCNF.",
        token_count=6,
        metadata=ChunkMetadata(
            source_file="dbms.pdf",
            page=1,
            page_kind="pdf_page",
            extraction="native",
            subject="Database Management Systems",
            doc_type=DocumentType.NOTES,
            unit=1,
            year=2025,
        ),
    )
    vectors = embedder.embed_texts([sc_chunk.text, stale_dbms.text], task=EmbeddingTask.DOCUMENT)
    store.upsert([sc_chunk, stale_dbms], vectors)
    store.close()

    app.dependency_overrides[get_settings] = lambda: real_settings
    try:
        client = TestClient(app)
        # Sequential /ask after 400 error must not leak Qdrant file lock
        bad = client.post("/ask", json={"query": "hello", "subject": "Unknown Subject"})
        assert bad.status_code == 400

        # Unfiltered query must exclude stale unconfigured Database Management Systems chunk
        unfiltered = client.post("/ask", json={"query": "BCNF"})
        assert unfiltered.status_code == 200
        assert unfiltered.json()["refused"] is True

        # Concurrent requests must share the thread-safe store without Storage lock errors
        def _ask(_idx: int) -> int:
            return client.post(
                "/ask",
                json={"query": "McCulloch-Pitts neuron", "subject": "Soft Computing"},
            ).status_code

        with ThreadPoolExecutor(max_workers=6) as pool:
            codes = list(pool.map(_ask, range(6)))
        assert codes == [200] * 6
    finally:
        app.dependency_overrides.clear()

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
from app.generation.models import REFUSAL_MESSAGE, RawAnswer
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
            subject="Database Management Systems",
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
    assert "Database Management Systems" in data["subjects"]
    assert "Operating Systems" in data["subjects"]
    assert "Computer Networks" in data["subjects"]


def test_post_ask_successful_grounded_answer(client):
    response = client.post(
        "/ask",
        json={
            "query": "What is a primary key?",
            "subject": "Database Management Systems",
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
    assert cit["page_kind"] == "pdf_page"
    assert "entity integrity" in cit["snippet"]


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
            "subject": "database management systems",  # lowercase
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

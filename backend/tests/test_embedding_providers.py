"""Tests for Gemini, BGE, and Fake embedding providers and error paths."""

import json
from unittest.mock import MagicMock

import httpx
import pytest
from app.retrieval.base import EmbeddingTask
from app.retrieval.bge import BGE_QUERY_PREFIX, BGEEmbeddingClient
from app.retrieval.errors import (
    EmbeddingProviderError,
    EmbeddingTimeoutError,
    MissingApiKeyError,
    RateLimitError,
)
from app.retrieval.fake import FakeEmbeddingClient
from app.retrieval.gemini import GeminiEmbeddingClient


def test_gemini_missing_api_key_raises_actionable_error():
    client = GeminiEmbeddingClient(api_key=None)
    with pytest.raises(MissingApiKeyError, match="GEMINI_API_KEY is not configured"):
        client.embed_texts(["hello"])

    client_empty = GeminiEmbeddingClient(api_key="   ")
    with pytest.raises(MissingApiKeyError):
        client_empty.embed_texts(["hello"])


def test_gemini_success_with_mocked_http():
    def mock_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-goog-api-key") == "secret-test-key"
        assert request.url.path == ("/v1beta/models/gemini-embedding-001:batchEmbedContents")
        payload = json.loads(request.content)
        assert [item["taskType"] for item in payload["requests"]] == [
            "RETRIEVAL_DOCUMENT",
            "RETRIEVAL_DOCUMENT",
        ]
        assert all(item["outputDimensionality"] == 4 for item in payload["requests"])
        body = httpx.Response(
            200,
            json={
                "embeddings": [
                    {"values": [0.1, 0.2, 0.3, 0.4]},
                    {"values": [-0.1, -0.2, -0.3, -0.4]},
                ]
            },
        )
        return body

    mock_client = httpx.Client(transport=httpx.MockTransport(mock_handler))
    gemini = GeminiEmbeddingClient(
        api_key="secret-test-key",
        dimension=4,
        client=mock_client,
    )

    vectors = gemini.embed_texts(["doc1", "doc2"], task=EmbeddingTask.DOCUMENT)
    assert len(vectors) == 2
    assert vectors[0] == [0.1, 0.2, 0.3, 0.4]
    assert vectors[1] == [-0.1, -0.2, -0.3, -0.4]


def test_gemini_rate_limit_retry_exhausted_raises_ratelimiterror(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    attempts = 0

    def mock_handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(429, json={"error": {"message": "Rate limit exceeded"}})

    mock_client = httpx.Client(transport=httpx.MockTransport(mock_handler))
    gemini = GeminiEmbeddingClient(
        api_key="secret-key",
        max_retries=2,
        client=mock_client,
    )

    with pytest.raises(RateLimitError, match="rate limit exceeded"):
        gemini.embed_texts(["text"])
    assert attempts == 3  # Initial + 2 retries


def test_gemini_transient_error_recovers_on_retry(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    attempts = 0

    def mock_handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503, json={"error": {"message": "Temporary unavailable"}})
        return httpx.Response(200, json={"embeddings": [{"values": [0.5, 0.5]}]})

    mock_client = httpx.Client(transport=httpx.MockTransport(mock_handler))
    gemini = GeminiEmbeddingClient(
        api_key="secret-key",
        dimension=2,
        max_retries=2,
        client=mock_client,
    )

    vectors = gemini.embed_texts(["text"])
    assert len(vectors) == 1
    assert vectors[0] == [0.5, 0.5]
    assert attempts == 2


def test_gemini_timeout_exhausted_raises_embeddingtimeouterror(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)

    def mock_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Read timed out")

    mock_client = httpx.Client(transport=httpx.MockTransport(mock_handler))
    gemini = GeminiEmbeddingClient(
        api_key="secret-key",
        timeout=5.0,
        max_retries=1,
        client=mock_client,
    )

    with pytest.raises(EmbeddingTimeoutError, match="timed out after 5.0s"):
        gemini.embed_texts(["text"])


def test_gemini_unauthorized_fails_immediately_without_logging_key():
    key = "super-secret-key-that-must-not-leak"

    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "API key not valid"}})

    mock_client = httpx.Client(transport=httpx.MockTransport(mock_handler))
    gemini = GeminiEmbeddingClient(
        api_key=key,
        client=mock_client,
    )

    with pytest.raises(EmbeddingProviderError) as exc_info:
        gemini.embed_texts(["text"])

    # Error message must never leak the API key
    assert key not in str(exc_info.value)
    assert "authentication failed" in str(exc_info.value)


def test_gemini_empty_input_returns_empty_without_calls():
    gemini = GeminiEmbeddingClient(api_key="any")
    assert gemini.embed_texts([]) == []


def test_gemini_rejects_non_finite_embedding_values():
    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b'{"embeddings":[{"values":[NaN,0.5]}]}',
        )

    mock_client = httpx.Client(transport=httpx.MockTransport(mock_handler))
    gemini = GeminiEmbeddingClient(api_key="test-key", dimension=2, client=mock_client)
    with pytest.raises(EmbeddingProviderError, match="invalid numeric values"):
        gemini.embed_texts(["text"])


def test_bge_query_prefix_and_document_prefix():
    mock_model = MagicMock()
    mock_model.encode.return_value = [[0.1, 0.2], [0.3, 0.4]]

    client = BGEEmbeddingClient(
        model_name="BAAI/bge-small-en-v1.5", dimension=2, model_instance=mock_model
    )

    # Document task: no prefix
    client.embed_texts(["hello doc"], task=EmbeddingTask.DOCUMENT)
    mock_model.encode.assert_called_with(
        ["hello doc"],
        normalize_embeddings=True,
        show_progress_bar=False,
    )

    # Query task: prefix applied
    client.embed_texts(["what is sql?"], task=EmbeddingTask.QUERY)
    mock_model.encode.assert_called_with(
        [f"{BGE_QUERY_PREFIX}what is sql?"],
        normalize_embeddings=True,
        show_progress_bar=False,
    )


def test_bge_missing_dependency_raises_instruction(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def mock_import(name, *args, **kwargs):
        if name == "sentence_transformers":
            raise ImportError("No module named sentence_transformers")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", mock_import)

    client = BGEEmbeddingClient()
    with pytest.raises(EmbeddingProviderError, match="uv sync --extra bge"):
        client.embed_texts(["some text"])


def test_bge_rejects_unexpected_vector_dimension():
    mock_model = MagicMock()
    mock_model.encode.return_value = [[0.1, 0.2]]
    client = BGEEmbeddingClient(dimension=3, model_instance=mock_model)
    with pytest.raises(EmbeddingProviderError, match="expected 3 finite values"):
        client.embed_texts(["text"])


def test_fake_embedding_client_deterministic_and_normalized():
    client = FakeEmbeddingClient(dimension=32)
    vec1 = client.embed_texts(["Operating Systems Notes"])
    vec2 = client.embed_texts(["Operating Systems Notes"])

    assert vec1 == vec2
    assert len(vec1[0]) == 32
    # Check normalization: sum of squares ~ 1.0
    norm_sq = sum(x * x for x in vec1[0])
    assert pytest.approx(norm_sq, abs=1e-3) == 1.0

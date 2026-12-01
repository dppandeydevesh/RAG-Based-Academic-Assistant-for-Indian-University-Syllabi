"""Gemini embedding client using REST API with bounded retries and exponential backoff."""

import logging
import math
import random
import time
from collections.abc import Sequence

import httpx

from app.retrieval.base import EmbeddingClient, EmbeddingTask
from app.retrieval.errors import (
    EmbeddingProviderError,
    EmbeddingTimeoutError,
    MissingApiKeyError,
    RateLimitError,
)

logger = logging.getLogger(__name__)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"


class GeminiEmbeddingClient(EmbeddingClient):
    """Embeds text using the Google Gemini batchEmbedContents REST API."""

    def __init__(
        self,
        api_key: str | None,
        model_name: str = "gemini-embedding-001",
        dimension: int = 768,
        timeout: float = 30.0,
        max_retries: int = 3,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key.strip() if api_key else None
        self._model_name = model_name
        self._dimension = dimension
        self._timeout = timeout
        self._max_retries = max_retries
        self._client = client
        self._owns_client = client is None

    @property
    def provider(self) -> str:
        return "gemini"

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        return self._dimension

    def _get_client(self) -> httpx.Client:
        if self._client is not None:
            return self._client
        self._client = httpx.Client(timeout=self._timeout)
        return self._client

    def close(self) -> None:
        """Close the reusable HTTP client when this instance created it."""
        if self._owns_client and self._client is not None:
            self._client.close()
            self._client = None

    def embed_texts(
        self,
        texts: Sequence[str],
        *,
        task: EmbeddingTask = EmbeddingTask.DOCUMENT,
    ) -> list[list[float]]:
        """Call batchEmbedContents with exponential backoff on transient errors."""
        if not texts:
            return []
        if not self._api_key:
            raise MissingApiKeyError(
                "GEMINI_API_KEY is not configured. Set GEMINI_API_KEY in your environment or .env, "
                "or switch to EMBEDDING_PROVIDER=bge or fake."
            )

        model_path = (
            self._model_name
            if self._model_name.startswith("models/")
            else f"models/{self._model_name}"
        )
        url = f"{GEMINI_API_BASE}/{model_path}:batchEmbedContents"
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }

        # Build requests payload matching Gemini batchEmbedContents specification
        requests_payload = [
            {
                "model": model_path,
                "content": {"parts": [{"text": t}]},
                "taskType": task.value,
                "outputDimensionality": self._dimension,
            }
            for t in texts
        ]
        payload = {"requests": requests_payload}

        client = self._get_client()
        last_error: Exception | None = None
        last_status_code: int | None = None

        for attempt in range(self._max_retries + 1):
            try:
                response = client.post(url, json=payload, headers=headers)
                last_status_code = response.status_code

                if response.status_code == 200:
                    try:
                        data = response.json()
                    except (ValueError, httpx.DecodingError) as exc:
                        raise EmbeddingProviderError(
                            "Gemini API returned invalid JSON payload."
                        ) from exc
                    if not isinstance(data, dict):
                        raise EmbeddingProviderError("Gemini API response was not a JSON object.")
                    raw_embeddings = data.get("embeddings")
                    if not isinstance(raw_embeddings, list):
                        raise EmbeddingProviderError(
                            "Gemini API response did not contain an 'embeddings' list."
                        )
                    if len(raw_embeddings) != len(texts):
                        raise EmbeddingProviderError(
                            f"Gemini API returned {len(raw_embeddings)} embeddings, "
                            f"expected {len(texts)}."
                        )
                    results: list[list[float]] = []
                    for item in raw_embeddings:
                        if not isinstance(item, dict):
                            raise EmbeddingProviderError(
                                "Gemini API embedding item was not a JSON object."
                            )
                        values = item.get("values")
                        actual_len = len(values) if isinstance(values, list) else None
                        if not isinstance(values, list) or actual_len != self._dimension:
                            raise EmbeddingProviderError(
                                f"Invalid embedding vector returned: expected {self._dimension} "
                                f"floats, got {actual_len}."
                            )
                        if not all(
                            isinstance(v, (int, float))
                            and not isinstance(v, bool)
                            and math.isfinite(v)
                            for v in values
                        ):
                            raise EmbeddingProviderError(
                                "Gemini API returned an embedding containing invalid "
                                "numeric values."
                            )
                        results.append([float(v) for v in values])
                    return results

                # Handle rate limiting (429) and transient server errors (500, 502, 503, 504)
                if response.status_code in {429, 500, 502, 503, 504}:
                    if attempt < self._max_retries:
                        backoff = (1.5**attempt) + random.uniform(0.1, 0.5)
                        logger.warning(
                            "Gemini API transient status %d on attempt %d/%d; retrying in %.2fs",
                            response.status_code,
                            attempt + 1,
                            self._max_retries,
                            backoff,
                        )
                        time.sleep(backoff)
                        continue
                    if response.status_code == 429:
                        raise RateLimitError(
                            f"Gemini API rate limit exceeded after {self._max_retries} retries."
                        )

                # Non-retryable client errors
                if response.status_code in {401, 403}:
                    raise EmbeddingProviderError(
                        f"Gemini API authentication failed (HTTP {response.status_code}). "
                        "Verify that your GEMINI_API_KEY is valid."
                    )

                error_detail = "Unknown error"
                try:
                    error_json = response.json()
                    error_detail = error_json.get("error", {}).get("message", response.text)
                except Exception:
                    error_detail = response.text[:200]
                raise EmbeddingProviderError(
                    f"Gemini API error (HTTP {response.status_code}): {error_detail}"
                )

            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_error = exc
                if attempt < self._max_retries:
                    backoff = (1.5**attempt) + random.uniform(0.1, 0.5)
                    logger.warning(
                        "Gemini API connection error (%s) on attempt %d/%d; retrying in %.2fs",
                        type(exc).__name__,
                        attempt + 1,
                        self._max_retries,
                        backoff,
                    )
                    time.sleep(backoff)
                    continue

        if last_status_code == 429:
            raise RateLimitError(
                f"Gemini API rate limit exceeded after {self._max_retries} retries."
            )
        if isinstance(last_error, httpx.TimeoutException):
            raise EmbeddingTimeoutError(
                f"Gemini API timed out after {self._timeout}s ({self._max_retries} retries)."
            )
        raise EmbeddingProviderError(
            f"Gemini API request failed after {self._max_retries} retries: {last_error}"
        )

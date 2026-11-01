"""Gemini generation client using REST API with structured JSON output and backoff."""

import logging
import random
import time
from collections.abc import Sequence

import httpx

from app.generation.base import LLMClient
from app.generation.errors import (
    GenerationProviderError,
    GenerationTimeoutError,
    MalformedGenerationError,
    MissingApiKeyError,
    RateLimitError,
)
from app.generation.models import RawAnswer
from app.generation.prompt import SYSTEM_INSTRUCTION, build_user_prompt
from app.retrieval.base import SearchResult

logger = logging.getLogger(__name__)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"

# Official REST JSON schema for structured generation
RAW_ANSWER_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "answer": {
            "type": "STRING",
            "description": (
                "Factual answer based strictly on context, or "
                "'Not found in the provided sources' if unsupported."
            ),
        },
        "cited_chunk_ids": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
            "description": "Chunk IDs from the context supporting the answer. Empty if refused.",
        },
    },
    "required": ["answer", "cited_chunk_ids"],
}


class GeminiLLMClient(LLMClient):
    """Generates structured answers using the Google Gemini generateContent REST API."""

    def __init__(
        self,
        api_key: str | None,
        model_name: str = "gemini-3.8-flash",
        timeout: float = 30.0,
        max_retries: int = 3,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key.strip() if api_key else None
        self._model_name = model_name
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

    def generate_raw_answer(
        self,
        query: str,
        context_chunks: Sequence[SearchResult],
    ) -> RawAnswer:
        """Call generateContent with structured output and exponential backoff."""
        if not self._api_key:
            raise MissingApiKeyError(
                "GEMINI_API_KEY is not configured. Set GEMINI_API_KEY in your environment or .env, "
                "or switch to GENERATION_PROVIDER=fake."
            )

        model_path = (
            self._model_name
            if self._model_name.startswith("models/")
            else f"models/{self._model_name}"
        )
        url = f"{GEMINI_API_BASE}/{model_path}:generateContent"
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }

        user_content = build_user_prompt(query, context_chunks)
        payload = {
            "systemInstruction": {
                "parts": [{"text": SYSTEM_INSTRUCTION}],
            },
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": user_content}],
                }
            ],
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
                "responseSchema": RAW_ANSWER_SCHEMA,
            },
        }

        client = self._get_client()
        last_error: Exception | None = None
        last_status_code: int | None = None

        for attempt in range(self._max_retries + 1):
            try:
                response = client.post(url, json=payload, headers=headers)
                last_status_code = response.status_code

                if response.status_code == 200:
                    data = response.json()
                    candidates = data.get("candidates")
                    if not isinstance(candidates, list) or len(candidates) == 0:
                        raise MalformedGenerationError(
                            "Gemini API returned no response candidates."
                        )

                    candidate = candidates[0]
                    parts = candidate.get("content", {}).get("parts", [])
                    text_parts = [
                        p.get("text", "")
                        for p in parts
                        if isinstance(p, dict) and "text" in p and not p.get("thought", False)
                    ]
                    raw_text = "".join(text_parts).strip()
                    if not raw_text:
                        raise MalformedGenerationError(
                            "Gemini candidate content did not contain text."
                        )

                    try:
                        return RawAnswer.model_validate_json(raw_text)
                    except Exception as exc:
                        raise MalformedGenerationError(
                            f"Model output failed RawAnswer validation: {exc}"
                        ) from exc

                # Handle transient errors (429, 500, 502, 503, 504)
                if response.status_code in {429, 500, 502, 503, 504}:
                    if attempt < self._max_retries:
                        backoff = (1.5**attempt) + random.uniform(0.1, 0.5)
                        logger.warning(
                            "Gemini generation status %d on attempt %d/%d; retrying in %.2fs",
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

                # Non-retryable auth errors
                if response.status_code in {401, 403}:
                    raise GenerationProviderError(
                        f"Gemini API authentication failed (HTTP {response.status_code}). "
                        "Verify that your GEMINI_API_KEY is valid."
                    )

                error_detail = "Unknown error"
                try:
                    error_json = response.json()
                    error_detail = error_json.get("error", {}).get("message", response.text)
                except Exception:
                    error_detail = response.text[:200]
                raise GenerationProviderError(
                    f"Gemini API generation error (HTTP {response.status_code}): {error_detail}"
                )

            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_error = exc
                if attempt < self._max_retries:
                    backoff = (1.5**attempt) + random.uniform(0.1, 0.5)
                    logger.warning(
                        "Gemini generation connection error (%s) attempt %d/%d; retry in %.2fs",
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
            raise GenerationTimeoutError(
                f"Gemini API timed out after {self._timeout}s ({self._max_retries} retries)."
            )
        raise GenerationProviderError(
            f"Gemini API generation request failed after {self._max_retries} retries: {last_error}"
        )

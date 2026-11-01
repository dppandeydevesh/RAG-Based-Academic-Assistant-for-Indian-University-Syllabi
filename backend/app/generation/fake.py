"""Deterministic fake LLM client for offline tests."""

from collections.abc import Callable, Sequence

from app.generation.base import LLMClient
from app.generation.models import REFUSAL_MESSAGE, RawAnswer
from app.retrieval.base import SearchResult


class FakeLLMClient(LLMClient):
    """Deterministic, offline fake LLM client for testing without credentials or network calls."""

    def __init__(
        self,
        *,
        model_name: str = "fake-generation-v1",
        canned_answers: dict[str, RawAnswer] | None = None,
        handler: Callable[[str, Sequence[SearchResult]], RawAnswer] | None = None,
        error_to_raise: Exception | None = None,
    ) -> None:
        self._model_name = model_name
        self._canned_answers = canned_answers or {}
        self._handler = handler
        self._error_to_raise = error_to_raise

    @property
    def provider(self) -> str:
        return "fake"

    @property
    def model_name(self) -> str:
        return self._model_name

    def generate_raw_answer(
        self,
        query: str,
        context_chunks: Sequence[SearchResult],
    ) -> RawAnswer:
        if self._error_to_raise is not None:
            raise self._error_to_raise

        if self._handler is not None:
            return self._handler(query, context_chunks)

        if query in self._canned_answers:
            return self._canned_answers[query]

        # If context is empty or query asks for refusal
        if not context_chunks or "refuse" in query.lower() or "unsupported" in query.lower():
            return RawAnswer(answer=REFUSAL_MESSAGE, cited_chunk_ids=[])

        # Default source-grounded response citing available chunks
        first_chunk = context_chunks[0]
        summary = first_chunk.text.split("\n")[0].strip()
        return RawAnswer(
            answer=f"According to the provided sources: {summary}",
            cited_chunk_ids=[first_chunk.chunk_id],
        )

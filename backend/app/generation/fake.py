"""Deterministic offline LLM double for tests and local smoke checks.

This client never supplies academic facts from memory. Without an explicit canned
test response, it returns a short excerpt copied from a retrieved passage.
"""

from collections.abc import Callable, Sequence

from app.generation.base import LLMClient
from app.generation.models import REFUSAL_MESSAGE, RawAnswer
from app.retrieval.base import SearchResult


class FakeLLMClient(LLMClient):
    """Return configured test answers or source text, without making factual claims."""

    def __init__(
        self,
        *,
        canned_answers: dict[str, RawAnswer] | None = None,
        answer_factory: Callable[[str, Sequence[SearchResult]], RawAnswer] | None = None,
    ) -> None:
        self._canned_answers = canned_answers or {}
        self._answer_factory = answer_factory

    @property
    def provider(self) -> str:
        return "fake"

    @property
    def model_name(self) -> str:
        return "deterministic-source-excerpt"

    def generate_raw_answer(
        self,
        query: str,
        context_chunks: Sequence[SearchResult],
    ) -> RawAnswer:
        """Use an explicit fixture, or quote the first retrieved passage verbatim."""
        if query in self._canned_answers:
            return self._canned_answers[query]
        if query.strip().casefold().startswith(("unsupported:", "refuse:")):
            return RawAnswer(answer=REFUSAL_MESSAGE, cited_chunk_ids=[])
        if self._answer_factory is not None:
            return self._answer_factory(query, context_chunks)
        if not context_chunks:
            return RawAnswer(answer=REFUSAL_MESSAGE, cited_chunk_ids=[])

        chunk = context_chunks[0]
        excerpt = chunk.text.strip()[:800]
        if not excerpt:
            return RawAnswer(answer=REFUSAL_MESSAGE, cited_chunk_ids=[])
        return RawAnswer(
            answer=f"Offline source excerpt (no generated answer):\n\n{excerpt}",
            cited_chunk_ids=[chunk.chunk_id],
        )

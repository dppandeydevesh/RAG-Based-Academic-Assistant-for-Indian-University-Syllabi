"""Abstract interface for LLM generation clients."""

from abc import ABC, abstractmethod
from collections.abc import Sequence

from app.generation.models import RawAnswer
from app.retrieval.base import SearchResult


class LLMClient(ABC):
    """Abstract interface for structured language model generation."""

    @property
    @abstractmethod
    def provider(self) -> str:
        """Provider identifier (e.g. 'gemini', 'fake')."""

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Model identifier (e.g. 'gemini-3.8-flash')."""

    @abstractmethod
    def generate_raw_answer(
        self,
        query: str,
        context_chunks: Sequence[SearchResult],
    ) -> RawAnswer:
        """Generate a raw structured answer from context chunks."""

    def close(self) -> None:
        """Release underlying HTTP client or network resources."""
        return None

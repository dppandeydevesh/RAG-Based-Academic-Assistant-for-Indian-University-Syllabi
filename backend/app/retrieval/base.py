"""Small, typed interfaces for embeddings and vector storage."""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from app.ingestion.models import Chunk, ChunkMetadata, DocumentType


class EmbeddingTask(StrEnum):
    """Downstream task types applied to embedding requests."""

    DOCUMENT = "RETRIEVAL_DOCUMENT"
    QUERY = "RETRIEVAL_QUERY"


class VectorFilter(BaseModel):
    """Metadata predicates for dense vector search."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    subject: str | None = None
    allowed_subjects: tuple[str, ...] | None = None
    doc_type: DocumentType | None = None
    exclude_doc_types: tuple[DocumentType, ...] = ()
    unit: int | None = Field(default=None, ge=1, le=99)
    year: int | None = Field(default=None, ge=1900, le=2200)
    source_file: str | None = None


class SearchResult(BaseModel):
    """A single retrieved chunk match with similarity/fusion score and provenance."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    chunk_id: str
    document_id: str
    score: float
    text: str
    metadata: ChunkMetadata
    dense_score: float | None = None
    bm25_score: float | None = None


class EmbeddingClient(ABC):
    """Abstract interface for dense text embedding providers."""

    @property
    @abstractmethod
    def provider(self) -> str:
        """The identifier of the embedding provider (e.g. 'gemini', 'bge', 'fake')."""

    @property
    @abstractmethod
    def model_name(self) -> str:
        """The specific model name/checkpoint."""

    @property
    @abstractmethod
    def dimension(self) -> int:
        """The dimensionality of the output vectors."""

    @abstractmethod
    def embed_texts(
        self,
        texts: Sequence[str],
        *,
        task: EmbeddingTask = EmbeddingTask.DOCUMENT,
    ) -> list[list[float]]:
        """Compute embedding vectors for a sequence of texts."""

    def embed_query(self, query: str) -> list[float]:
        """Compute an embedding vector for a single search query."""
        results = self.embed_texts([query], task=EmbeddingTask.QUERY)
        return results[0]

    def close(self) -> None:
        """Release provider resources when the implementation owns any."""
        return None


class VectorStore(ABC):
    """Abstract interface for local vector storage and similarity search."""

    @abstractmethod
    def upsert(
        self,
        chunks: Sequence[Chunk],
        vectors: Sequence[Sequence[float]],
    ) -> int:
        """Insert or replace chunk vectors and metadata. Returns count of inserted items."""

    @abstractmethod
    def search(
        self,
        query_vector: Sequence[float],
        *,
        top_k: int = 5,
        filters: VectorFilter | None = None,
    ) -> list[SearchResult]:
        """Find the top-k most similar chunks matching optional metadata filters."""

    @abstractmethod
    def delete_chunks(self, chunk_ids: Sequence[str]) -> int:
        """Remove chunks by their unique chunk IDs. Returns count of deleted points."""

    @abstractmethod
    def get_chunks(self, chunk_ids: Sequence[str]) -> list[Chunk]:
        """Retrieve stored chunk records by their chunk IDs."""

    @abstractmethod
    def count(self) -> int:
        """Return the total number of chunks in the collection."""

    @abstractmethod
    def scroll_chunks(
        self,
        filters: VectorFilter | None = None,
        limit: int | None = None,
    ) -> list[Chunk]:
        """Retrieve stored chunk records, optionally matching metadata filters."""

    @abstractmethod
    def close(self) -> None:
        """Release underlying connections or storage resources."""

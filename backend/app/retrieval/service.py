"""Dense retrieval service for querying embedded academic chunks."""

from app.retrieval.base import EmbeddingClient, SearchResult, VectorFilter, VectorStore


class RetrievalService:
    """Orchestrates query embedding, vector similarity search, and threshold filtering."""

    def __init__(
        self,
        embedding_client: EmbeddingClient,
        vector_store: VectorStore,
        *,
        default_top_k: int = 5,
        score_threshold: float = 0.35,
    ) -> None:
        self.embedding_client = embedding_client
        self.vector_store = vector_store
        self.default_top_k = default_top_k
        self.score_threshold = score_threshold

    def retrieve(
        self,
        query: str,
        *,
        top_k: int | None = None,
        filters: VectorFilter | None = None,
        score_threshold: float | None = None,
    ) -> list[SearchResult]:
        """Embed a search query and retrieve matching chunks above the score threshold.

        Preserves exact stored chunk text and metadata provenance. Never invents
        or modifies source snippets or page citations.
        """
        cleaned_query = query.strip()
        if not cleaned_query:
            return []

        effective_top_k = top_k if top_k is not None else self.default_top_k
        effective_threshold = (
            score_threshold if score_threshold is not None else self.score_threshold
        )

        query_vector = self.embedding_client.embed_query(cleaned_query)
        results = self.vector_store.search(
            query_vector,
            top_k=effective_top_k,
            filters=filters,
        )

        filtered = [r for r in results if r.score >= effective_threshold]
        filtered.sort(key=lambda r: r.score, reverse=True)
        return filtered

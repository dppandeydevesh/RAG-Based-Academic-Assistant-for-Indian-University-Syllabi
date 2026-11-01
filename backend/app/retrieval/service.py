"""Dense and hybrid retrieval service for querying embedded academic chunks."""

from app.retrieval.base import EmbeddingClient, SearchResult, VectorFilter, VectorStore
from app.retrieval.bm25 import BM25Retriever
from app.retrieval.fusion import DEFAULT_RRF_K, reciprocal_rank_fusion


class RetrievalService:
    """Orchestrates query embedding, vector similarity search, BM25, and RRF fusion."""

    def __init__(
        self,
        embedding_client: EmbeddingClient,
        vector_store: VectorStore,
        *,
        bm25_retriever: BM25Retriever | None = None,
        default_top_k: int = 5,
        score_threshold: float = 0.35,
        rrf_k: int = DEFAULT_RRF_K,
    ) -> None:
        self.embedding_client = embedding_client
        self.vector_store = vector_store
        self.bm25_retriever = bm25_retriever
        self.default_top_k = default_top_k
        self.score_threshold = score_threshold
        self.rrf_k = rrf_k

    def refresh_bm25(self) -> int:
        """Reload indexed chunks from vector store into the in-memory BM25 retriever."""
        if self.bm25_retriever is None:
            return 0
        chunks = self.vector_store.scroll_chunks()
        return self.bm25_retriever.index_chunks(chunks)

    def retrieve(
        self,
        query: str,
        *,
        top_k: int | None = None,
        filters: VectorFilter | None = None,
        score_threshold: float | None = None,
    ) -> list[SearchResult]:
        """Retrieve matching chunks above evidence thresholds using hybrid RRF or dense retrieval.

        Dense candidates must satisfy the dense evidence threshold (score_threshold >= 0.35).
        Lexical BM25 candidates must have strictly positive overlap (score > 0.0).
        If both channels produce zero candidates, returns an empty list to guarantee refusal.
        Preserves exact stored chunk text and metadata provenance.
        """
        cleaned_query = query.strip()
        if not cleaned_query:
            return []

        effective_top_k = top_k if top_k is not None else self.default_top_k
        effective_threshold = (
            score_threshold if score_threshold is not None else self.score_threshold
        )

        # 1. Dense retrieval channel
        query_vector = self.embedding_client.embed_query(cleaned_query)
        dense_matches = self.vector_store.search(
            query_vector,
            top_k=effective_top_k,
            filters=filters,
        )

        # Dense evidence gate: exclude weak positive similarity below configured threshold
        dense_candidates: list[SearchResult] = [
            SearchResult(
                chunk_id=m.chunk_id,
                document_id=m.document_id,
                score=m.score,
                text=m.text,
                metadata=m.metadata,
                dense_score=m.score,
                bm25_score=m.bm25_score,
            )
            for m in dense_matches
            if m.score >= effective_threshold
        ]
        dense_candidates.sort(key=lambda r: r.score, reverse=True)

        # If BM25 retriever is not attached, run dense-only mode
        if self.bm25_retriever is None:
            return dense_candidates[:effective_top_k]

        # 2. Sparse BM25 retrieval channel
        bm25_matches = self.bm25_retriever.search(
            cleaned_query,
            top_k=effective_top_k,
            filters=filters,
        )
        # Lexical evidence gate: chunks with score <= 0.0 have no lexical overlap
        bm25_candidates = [m for m in bm25_matches if m.score > 0.0]

        # 3. Gating assertion across channels
        if not dense_candidates and not bm25_candidates:
            return []

        # 4. Reciprocal Rank Fusion across dense and lexical channels
        fused = reciprocal_rank_fusion(
            [dense_candidates, bm25_candidates],
            k=self.rrf_k,
        )
        return fused[:effective_top_k]

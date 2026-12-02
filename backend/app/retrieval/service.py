"""Dense and hybrid retrieval service for querying embedded academic chunks."""

import math

from app.retrieval.base import EmbeddingClient, SearchResult, VectorFilter, VectorStore
from app.retrieval.bm25 import BM25Retriever, tokenize
from app.retrieval.fusion import DEFAULT_RRF_K, reciprocal_rank_fusion
from app.retrieval.rerank import RerankerClient


def _passes_lexical_evidence_gate(query: str, text: str) -> bool:
    """Require meaningful content-token coverage when dense similarity fails to match."""
    query_tokens = [t for t in tokenize(query, remove_stopwords=True) if len(t) > 1]
    if not query_tokens:
        query_tokens = tokenize(query, remove_stopwords=False)
    unique_query = set(query_tokens)
    if not unique_query:
        return False

    doc_tokens = set(tokenize(text, remove_stopwords=False))
    if len(unique_query) == 1:
        return next(iter(unique_query)) in doc_tokens

    overlap = len(unique_query & doc_tokens)
    required = max(2, math.ceil(len(unique_query) * 0.5))
    return overlap >= required


class RetrievalService:
    """Orchestrates query embedding, vector similarity search, BM25, RRF fusion, and reranking."""

    def __init__(
        self,
        embedding_client: EmbeddingClient,
        vector_store: VectorStore,
        *,
        bm25_retriever: BM25Retriever | None = None,
        reranker: RerankerClient | None = None,
        default_top_k: int = 5,
        score_threshold: float = 0.35,
        rrf_k: int = DEFAULT_RRF_K,
    ) -> None:
        self.embedding_client = embedding_client
        self.vector_store = vector_store
        self.bm25_retriever = bm25_retriever
        self.reranker = reranker
        self.default_top_k = default_top_k
        self.score_threshold = score_threshold
        self.rrf_k = rrf_k

    def refresh_bm25(self) -> int:
        """Reload indexed chunks from vector store into the in-memory BM25 retriever."""
        if self.bm25_retriever is None:
            return 0
        chunks = self.vector_store.scroll_chunks()
        return self.bm25_retriever.index_chunks(chunks)

    def close(self) -> None:
        """Release underlying embedding client and vector store resources."""
        try:
            self.embedding_client.close()
        finally:
            self.vector_store.close()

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
        if effective_top_k < 1:
            raise ValueError("top_k must be at least 1.")
        effective_threshold = (
            score_threshold if score_threshold is not None else self.score_threshold
        )
        # Fetch a wider pool before RRF/reranking when secondary stages are attached,
        # while keeping pure dense top_k exact for direct vector search behavior.
        candidate_k = (
            min(max(effective_top_k * 3, effective_top_k + 10), 50)
            if (self.bm25_retriever is not None or self.reranker is not None)
            else effective_top_k
        )

        # 1. Dense retrieval channel
        query_vector = self.embedding_client.embed_query(cleaned_query)
        dense_matches = self.vector_store.search(
            query_vector,
            top_k=candidate_k,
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

        # If BM25 retriever is not attached, run dense-only mode (with optional rerank)
        if self.bm25_retriever is None:
            if self.reranker is not None and dense_candidates:
                dense_candidates = self.reranker.rerank(cleaned_query, dense_candidates)
            return dense_candidates[:effective_top_k]

        # 2. Sparse BM25 retrieval channel
        bm25_matches = self.bm25_retriever.search(
            cleaned_query,
            top_k=candidate_k,
            filters=filters,
        )
        # Lexical evidence gate: chunks with score <= 0.0 have no lexical overlap;
        # when dense retrieval finds nothing, require meaningful multi-term coverage too.
        bm25_candidates = [
            m
            for m in bm25_matches
            if m.score > 0.0
            and (dense_candidates or _passes_lexical_evidence_gate(cleaned_query, m.text))
        ]

        # 3. Gating assertion across channels
        if not dense_candidates and not bm25_candidates:
            return []

        # 4. Reciprocal Rank Fusion across dense and lexical channels
        fused = reciprocal_rank_fusion(
            [dense_candidates, bm25_candidates],
            k=self.rrf_k,
        )

        # 5. Optional explainable lexical reranking
        if self.reranker is not None and fused:
            fused = self.reranker.rerank(cleaned_query, fused)

        return fused[:effective_top_k]

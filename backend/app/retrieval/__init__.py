"""Retrieval package: embeddings, Qdrant vector storage, and document manifests."""

from app.retrieval.base import (
    EmbeddingClient,
    EmbeddingTask,
    SearchResult,
    VectorFilter,
    VectorStore,
)
from app.retrieval.bge import BGEEmbeddingClient
from app.retrieval.bm25 import BM25Retriever, tokenize
from app.retrieval.cache import CachedEmbeddingClient, EmbeddingCache
from app.retrieval.errors import (
    EmbeddingProviderError,
    EmbeddingTimeoutError,
    IndexIncompatibilityError,
    MissingApiKeyError,
    RateLimitError,
    RetrievalError,
)
from app.retrieval.factory import (
    create_bm25_retriever,
    create_embedding_client,
    create_manifest_store,
    create_retrieval_service,
    create_vector_store,
)
from app.retrieval.fake import FakeEmbeddingClient
from app.retrieval.fusion import DEFAULT_RRF_K, reciprocal_rank_fusion
from app.retrieval.gemini import GeminiEmbeddingClient
from app.retrieval.indexer import IndexingResult, IndexPipeline
from app.retrieval.manifest import DocumentManifest, ManifestStore
from app.retrieval.qdrant import QdrantVectorStore
from app.retrieval.service import RetrievalService

__all__ = [
    "BGEEmbeddingClient",
    "BM25Retriever",
    "CachedEmbeddingClient",
    "DEFAULT_RRF_K",
    "DocumentManifest",
    "EmbeddingCache",
    "EmbeddingClient",
    "EmbeddingProviderError",
    "EmbeddingTask",
    "EmbeddingTimeoutError",
    "FakeEmbeddingClient",
    "GeminiEmbeddingClient",
    "IndexIncompatibilityError",
    "IndexPipeline",
    "IndexingResult",
    "ManifestStore",
    "MissingApiKeyError",
    "QdrantVectorStore",
    "RateLimitError",
    "RetrievalError",
    "RetrievalService",
    "SearchResult",
    "VectorFilter",
    "VectorStore",
    "create_bm25_retriever",
    "create_embedding_client",
    "create_manifest_store",
    "create_retrieval_service",
    "create_vector_store",
    "reciprocal_rank_fusion",
    "tokenize",
]

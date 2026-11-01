"""Factory functions to instantiate retrieval components from application Settings."""

from app.config import Settings
from app.retrieval.base import EmbeddingClient
from app.retrieval.bge import BGEEmbeddingClient
from app.retrieval.cache import CachedEmbeddingClient, EmbeddingCache
from app.retrieval.fake import FakeEmbeddingClient
from app.retrieval.gemini import GeminiEmbeddingClient
from app.retrieval.manifest import ManifestStore
from app.retrieval.qdrant import QdrantVectorStore
from app.retrieval.service import RetrievalService


def create_embedding_client(
    settings: Settings | None = None,
    *,
    use_cache: bool = True,
) -> EmbeddingClient:
    """Create the configured embedding client, wrapped with disk caching if enabled."""
    settings = settings or Settings()
    inner: EmbeddingClient

    if settings.embedding_provider == "gemini":
        inner = GeminiEmbeddingClient(
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_embedding_model,
            dimension=settings.gemini_embedding_dim,
            timeout=settings.embedding_timeout_seconds,
            max_retries=settings.embedding_max_retries,
        )
    elif settings.embedding_provider == "bge":
        inner = BGEEmbeddingClient(
            model_name=settings.local_embedding_model,
            dimension=settings.local_embedding_dim,
        )
    elif settings.embedding_provider == "fake":
        inner = FakeEmbeddingClient(
            dimension=settings.gemini_embedding_dim,
            model_name="fake-embed-v1",
        )
    else:
        raise ValueError(f"Unsupported EMBEDDING_PROVIDER: {settings.embedding_provider}")

    if not use_cache:
        return inner

    cache = EmbeddingCache(settings.embedding_cache_dir)
    return CachedEmbeddingClient(
        inner=inner,
        cache=cache,
        batch_size=settings.embedding_batch_size,
    )


def create_vector_store(settings: Settings | None = None) -> QdrantVectorStore:
    """Create the configured local Qdrant vector store."""
    settings = settings or Settings()
    dim = (
        settings.gemini_embedding_dim
        if settings.embedding_provider in {"gemini", "fake"}
        else settings.local_embedding_dim
    )
    return QdrantVectorStore(
        path=settings.qdrant_path,
        collection_name=settings.qdrant_collection,
        dimension=dim,
    )


def create_manifest_store(settings: Settings | None = None) -> ManifestStore:
    """Create the configured SQLite document manifest store."""
    settings = settings or Settings()
    return ManifestStore(settings.sqlite_path)


def create_retrieval_service(
    settings: Settings | None = None,
    *,
    embedding_client: EmbeddingClient | None = None,
    vector_store: QdrantVectorStore | None = None,
) -> RetrievalService:
    """Create a configured retrieval service instance."""
    settings = settings or Settings()
    client = embedding_client or create_embedding_client(settings)
    store = vector_store or create_vector_store(settings)
    return RetrievalService(
        embedding_client=client,
        vector_store=store,
        default_top_k=settings.retrieval_top_k,
        score_threshold=settings.retrieval_score_threshold,
    )

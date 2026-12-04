"""Factory functions to instantiate retrieval components from application Settings."""

import logging

from app.config import Settings
from app.retrieval.atlas_store import AtlasBackedVectorStore
from app.retrieval.base import EmbeddingClient, VectorStore
from app.retrieval.bge import BGEEmbeddingClient
from app.retrieval.bm25 import BM25Retriever
from app.retrieval.cache import CachedEmbeddingClient, EmbeddingCache
from app.retrieval.fake import FakeEmbeddingClient
from app.retrieval.gemini import GeminiEmbeddingClient
from app.retrieval.indexer import recover_pending_cleanup
from app.retrieval.manifest import ManifestStore
from app.retrieval.qdrant import QdrantVectorStore
from app.retrieval.rerank import RerankerClient, TermOverlapReranker
from app.retrieval.service import RetrievalService

logger = logging.getLogger(__name__)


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


def create_vector_store(settings: Settings | None = None) -> VectorStore:
    """Create Qdrant locally, or Atlas-backed durable storage with a Qdrant query cache."""
    settings = settings or Settings()
    dim = (
        settings.gemini_embedding_dim
        if settings.embedding_provider in {"gemini", "fake"}
        else settings.local_embedding_dim
    )
    if settings.vector_store_provider == "atlas":
        if settings.mongodb_uri is None:
            raise ValueError("MONGODB_URI is required when VECTOR_STORE_PROVIDER=atlas")
        return AtlasBackedVectorStore(
            uri=settings.mongodb_uri.get_secret_value(),
            database=settings.mongodb_database,
            collection=settings.mongodb_collection,
            qdrant_path=settings.qdrant_path,
            qdrant_collection=settings.qdrant_collection,
            dimension=dim,
            embedding_provider=settings.embedding_provider,
            embedding_model=(
                "fake-embed-v1"
                if settings.embedding_provider == "fake"
                else settings.gemini_embedding_model
                if settings.embedding_provider == "gemini"
                else settings.local_embedding_model
            ),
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


def create_bm25_retriever(
    settings: Settings | None = None,
    *,
    vector_store: VectorStore | None = None,
) -> BM25Retriever:
    """Instantiate a BM25 retriever populated with chunks from local storage."""
    settings = settings or Settings()
    owns_store = vector_store is None
    store = vector_store or create_vector_store(settings)
    try:
        try:
            chunks = store.scroll_chunks()
        except Exception as exc:
            logger.warning(
                "Could not pre-load chunks for BM25 retriever from vector store: %s", exc
            )
            chunks = []
        return BM25Retriever(
            chunks=chunks,
            k1=settings.bm25_k1,
            b=settings.bm25_b,
        )
    finally:
        if owns_store:
            store.close()


def create_retrieval_service(
    settings: Settings | None = None,
    *,
    embedding_client: EmbeddingClient | None = None,
    vector_store: VectorStore | None = None,
    bm25_retriever: BM25Retriever | None = None,
    reranker: RerankerClient | None = None,
    manifest_store: ManifestStore | None = None,
) -> RetrievalService:
    """Create a configured hybrid retrieval service instance."""
    settings = settings or Settings()
    owns_client = embedding_client is None
    owns_store = vector_store is None
    owns_manifest = manifest_store is None and vector_store is None

    client = embedding_client or create_embedding_client(settings)
    store: VectorStore | None = None
    manifest: ManifestStore | None = manifest_store
    try:
        store = vector_store or create_vector_store(settings)
        if manifest is None and owns_manifest:
            manifest = create_manifest_store(settings)
        if manifest is not None:
            manifest.check_index_compatibility(
                provider=client.provider,
                model=client.model_name,
                dimension=client.dimension,
            )
            recover_pending_cleanup(manifest, store)
        bm25 = (
            bm25_retriever
            if bm25_retriever is not None
            else create_bm25_retriever(settings, vector_store=store)
        )
        active_reranker = (
            reranker
            if reranker is not None
            else (TermOverlapReranker() if getattr(settings, "enable_reranker", True) else None)
        )
        return RetrievalService(
            embedding_client=client,
            vector_store=store,
            bm25_retriever=bm25,
            reranker=active_reranker,
            default_top_k=settings.retrieval_top_k,
            score_threshold=settings.retrieval_score_threshold,
            rrf_k=settings.retrieval_rrf_k,
        )
    except Exception:
        if owns_store and store is not None:
            store.close()
        if owns_client:
            client.close()
        raise
    finally:
        if owns_manifest and manifest is not None:
            manifest.close()

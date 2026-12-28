"""Dependency injection providers and pooled runtime lifecycle for FastAPI routes."""

import hashlib
import inspect
import threading
from collections.abc import Callable, Generator
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from fastapi import Depends, HTTPException, status

from app.config import Settings, get_settings
from app.generation.factory import create_generation_service, create_llm_client
from app.generation.service import GroundedGenerationService
from app.retrieval.atlas_store import AtlasBackedVectorStore
from app.retrieval.base import VectorStore
from app.retrieval.bm25 import BM25Retriever
from app.retrieval.errors import IndexIncompatibilityError
from app.retrieval.factory import (
    create_bm25_retriever,
    create_embedding_client,
    create_manifest_store,
    create_retrieval_service,
    create_vector_store,
)
from app.retrieval.indexer import IndexPipeline, recover_pending_cleanup
from app.retrieval.manifest import DurableManifestSource
from app.retrieval.rerank import TermOverlapReranker

_ORIG_CREATE_VECTOR_STORE = create_vector_store
_ORIG_CREATE_GENERATION_SERVICE = create_generation_service


@dataclass
class _PooledVectorStore:
    store: VectorStore
    refcount: int = 0


_POOL_LOCK = threading.RLock()
_LIFESPAN_ACTIVE = False
_VECTOR_STORES: dict[tuple[str, str, int], _PooledVectorStore] = {}
_PINNED_KEYS: set[tuple[str, str, int]] = set()
_BM25_CACHE: dict[tuple[str, str, int, float, float], BM25Retriever] = {}


def _vector_store_key(settings: Settings) -> tuple[str, str, int] | None:
    if str(settings.qdrant_path) == ":memory:":
        return None
    dim = (
        settings.gemini_embedding_dim
        if settings.embedding_provider in {"gemini", "fake"}
        else settings.local_embedding_dim
    )
    identity = str(Path(settings.qdrant_path).resolve())
    if settings.vector_store_provider == "atlas" and settings.mongodb_uri is not None:
        fingerprint = hashlib.sha256(
            settings.mongodb_uri.get_secret_value().encode("utf-8")
        ).hexdigest()
        identity = (
            f"{identity}|atlas:{fingerprint}:{settings.mongodb_database}:"
            f"{settings.mongodb_collection}"
        )
    return (identity, settings.qdrant_collection, dim)


def set_runtime_lifespan(active: bool) -> None:
    """Enable or tear down long-lived runtime resource pooling for the FastAPI lifespan."""
    global _LIFESPAN_ACTIVE
    with _POOL_LOCK:
        _LIFESPAN_ACTIVE = active
        if not active:
            shutdown_runtime_pool()


def shutdown_runtime_pool() -> None:
    """Close any pinned/pooled Qdrant stores cleanly on application shutdown."""
    with _POOL_LOCK:
        _PINNED_KEYS.clear()
        _BM25_CACHE.clear()
        for key, entry in list(_VECTOR_STORES.items()):
            if entry.refcount <= 0:
                entry.store.close()
                _VECTOR_STORES.pop(key, None)


def _acquire_vector_store(settings: Settings) -> tuple[VectorStore, Callable[[], None]]:
    """Borrow a shared thread-safe vector store and release it cleanly on exit."""
    key = _vector_store_key(settings)
    if key is None or create_vector_store is not _ORIG_CREATE_VECTOR_STORE:
        store = create_vector_store(settings)
        return store, store.close

    with _POOL_LOCK:
        entry = _VECTOR_STORES.get(key)
        if entry is None:
            store = create_vector_store(settings)
            entry = _PooledVectorStore(store=store, refcount=0)
            _VECTOR_STORES[key] = entry
        entry.refcount += 1
        if _LIFESPAN_ACTIVE:
            _PINNED_KEYS.add(key)

    def _release() -> None:
        with _POOL_LOCK:
            current = _VECTOR_STORES.get(key)
            if current is None:
                return
            current.refcount = max(0, current.refcount - 1)
            if current.refcount == 0 and key not in _PINNED_KEYS:
                _VECTOR_STORES.pop(key, None)
                for bm25_key in [k for k in _BM25_CACHE if k[:3] == key]:
                    _BM25_CACHE.pop(bm25_key, None)
                current.store.close()

    return entry.store, _release


def _get_or_build_bm25(settings: Settings, store: VectorStore) -> BM25Retriever:
    """Return a cached BM25Retriever when lifespan is active, or build one per request."""
    key = _vector_store_key(settings)
    if key is None or not _LIFESPAN_ACTIVE:
        return create_bm25_retriever(settings, vector_store=store)

    bm25_key = (*key, settings.bm25_k1, settings.bm25_b)
    with _POOL_LOCK:
        cached = _BM25_CACHE.get(bm25_key)
        if cached is not None:
            return cached
        bm25 = create_bm25_retriever(settings, vector_store=store)
        _BM25_CACHE[bm25_key] = bm25
        return bm25


def refresh_runtime_bm25(settings: Settings) -> None:
    """Refresh any cached BM25Retriever after document ingestion succeeds."""
    key = _vector_store_key(settings)
    if key is None:
        return
    with _POOL_LOCK:
        targets = [bm25 for bm25_key, bm25 in _BM25_CACHE.items() if bm25_key[:3] == key]
        store_entry = _VECTOR_STORES.get(key)
    if store_entry is not None and targets:
        chunks = store_entry.store.scroll_chunks()
        for bm25 in targets:
            bm25.index_chunks(chunks)


def inspect_index_storage(settings: Settings) -> dict[str, int | bool]:
    """Read retrieval, durable-store, and SQLite index status through shared stores."""
    with ExitStack() as stack:
        vector_store, release_store = _acquire_vector_store(settings)
        stack.callback(release_store)
        manifest_store = create_manifest_store(settings)
        stack.callback(manifest_store.close)
        durable_count = 0
        durable_connected = False
        if settings.vector_store_provider == "atlas":
            if not isinstance(vector_store, AtlasBackedVectorStore):
                raise RuntimeError("Atlas provider did not create the Atlas-backed vector store")
            vector_store.check_connection()
            durable_count = vector_store.durable_count()
            durable_connected = True
        # Local records are only filled in by the first question or upload after a restart.
        manifests = (
            list(vector_store.manifests().values())
            if isinstance(vector_store, DurableManifestSource)
            else manifest_store.list_manifests()
        )
        return {
            "qdrant_points": vector_store.count(),
            "durable_chunks": durable_count,
            "durable_store_reachable": durable_connected,
            "indexed_documents": len(manifests),
            "indexed_chunks": sum(m.chunk_count for m in manifests if m.status == "indexed"),
        }


def get_generation_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> Generator[GroundedGenerationService, None, None]:
    """Instantiate or borrow the configured grounded generation service with guaranteed cleanup."""
    if create_generation_service is not _ORIG_CREATE_GENERATION_SERVICE:
        service = create_generation_service(settings)
        try:
            yield service
        finally:
            close_fn = getattr(service, "close", None)
            if callable(close_fn):
                close_fn()
        return

    with ExitStack() as stack:
        vector_store, release_store = _acquire_vector_store(settings)
        stack.callback(release_store)

        embedding_client = create_embedding_client(settings, use_cache=True)
        stack.callback(embedding_client.close)

        manifest_store = create_manifest_store(settings)
        try:
            manifest_store.check_index_compatibility(
                provider=embedding_client.provider,
                model=embedding_client.model_name,
                dimension=embedding_client.dimension,
            )
            if recover_pending_cleanup(manifest_store, vector_store):
                refresh_runtime_bm25(settings)
        except IndexIncompatibilityError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc
        finally:
            manifest_store.close()

        bm25 = _get_or_build_bm25(settings, vector_store)
        reranker = TermOverlapReranker() if getattr(settings, "enable_reranker", True) else None
        retrieval_service = create_retrieval_service(
            settings,
            embedding_client=embedding_client,
            vector_store=vector_store,
            bm25_retriever=bm25,
            reranker=reranker,
        )
        llm_client = create_llm_client(settings)
        stack.callback(llm_client.close)

        yield GroundedGenerationService(
            retrieval_service=retrieval_service,
            llm_client=llm_client,
        )


def get_index_pipeline(
    settings: Annotated[Settings, Depends(get_settings)],
) -> Generator[IndexPipeline, None, None]:
    """Instantiate and clean up IndexPipeline resources."""
    with ExitStack() as stack:
        embedding_client = create_embedding_client(settings, use_cache=True)
        stack.callback(embedding_client.close)
        vector_store, release_store = _acquire_vector_store(settings)
        stack.callback(release_store)
        manifest_store = create_manifest_store(settings)
        stack.callback(manifest_store.close)
        manifest_store.check_index_compatibility(
            provider=embedding_client.provider,
            model=embedding_client.model_name,
            dimension=embedding_client.dimension,
        )
        if recover_pending_cleanup(manifest_store, vector_store):
            refresh_runtime_bm25(settings)
        yield IndexPipeline(vector_store, manifest_store, embedding_client)


def resolve_override_pipeline(
    override: Callable[..., object],
    settings: Settings,
    stack: ExitStack,
) -> IndexPipeline:
    """Resolve an overridden get_index_pipeline dependency safely across plain/generator mocks."""
    sig = inspect.signature(override)
    result = override(settings) if sig.parameters else override()
    if inspect.isgenerator(result):
        stack.callback(result.close)
        return next(result)
    return result  # type: ignore[return-value]


__all__ = [
    "get_generation_service",
    "get_index_pipeline",
    "get_settings",
    "refresh_runtime_bm25",
    "resolve_override_pipeline",
    "set_runtime_lifespan",
    "shutdown_runtime_pool",
]

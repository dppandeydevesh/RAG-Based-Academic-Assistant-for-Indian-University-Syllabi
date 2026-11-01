"""Dependency injection providers for FastAPI routes."""

from collections.abc import Generator
from contextlib import ExitStack
from typing import Annotated

from fastapi import Depends

from app.config import Settings, get_settings
from app.generation.factory import create_generation_service
from app.generation.service import GroundedGenerationService
from app.retrieval.factory import (
    create_embedding_client,
    create_manifest_store,
    create_vector_store,
)
from app.retrieval.indexer import IndexPipeline


def get_generation_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> GroundedGenerationService:
    """Instantiate or retrieve the configured grounded generation service."""
    return create_generation_service(settings)


def get_index_pipeline(
    settings: Annotated[Settings, Depends(get_settings)],
) -> Generator[IndexPipeline, None, None]:
    """Instantiate and clean up request-scoped IndexPipeline resources."""
    with ExitStack() as stack:
        embedding_client = create_embedding_client(settings, use_cache=True)
        stack.callback(embedding_client.close)
        vector_store = create_vector_store(settings)
        stack.callback(vector_store.close)
        manifest_store = create_manifest_store(settings)
        stack.callback(manifest_store.close)
        pipeline = IndexPipeline(vector_store, manifest_store, embedding_client)
        yield pipeline


__all__ = [
    "get_generation_service",
    "get_index_pipeline",
    "get_settings",
]

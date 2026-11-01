"""Dependency injection providers for FastAPI routes."""

from collections.abc import Generator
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
    embedding_client = create_embedding_client(settings, use_cache=True)
    vector_store = create_vector_store(settings)
    manifest_store = create_manifest_store(settings)
    pipeline = IndexPipeline(vector_store, manifest_store, embedding_client)
    try:
        yield pipeline
    finally:
        manifest_store.close()
        vector_store.close()
        embedding_client.close()


__all__ = [
    "get_generation_service",
    "get_index_pipeline",
    "get_settings",
]

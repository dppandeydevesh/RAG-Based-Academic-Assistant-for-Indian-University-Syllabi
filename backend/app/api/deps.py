"""Dependency injection providers for FastAPI routes."""

from typing import Annotated

from fastapi import Depends

from app.config import Settings, get_settings
from app.generation.factory import create_generation_service
from app.generation.service import GroundedGenerationService


def get_generation_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> GroundedGenerationService:
    """Instantiate or retrieve the configured grounded generation service."""
    return create_generation_service(settings)


__all__ = [
    "get_generation_service",
    "get_settings",
]

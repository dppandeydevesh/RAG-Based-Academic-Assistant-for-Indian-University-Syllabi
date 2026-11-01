"""Dependency injection providers for FastAPI routes."""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from app.config import Settings
from app.generation.factory import create_generation_service
from app.generation.service import GroundedGenerationService


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()


def get_generation_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> GroundedGenerationService:
    """Instantiate or retrieve the configured grounded generation service."""
    return create_generation_service(settings)

"""API package exposing local endpoints for the academic assistant."""

from app.api.models import AskRequest, SubjectsResponse
from app.api.routes import router

__all__ = ["AskRequest", "SubjectsResponse", "router"]

"""Generation package: grounded answer generation, citations, and LLM clients."""

from app.generation.base import LLMClient
from app.generation.errors import (
    GenerationError,
    GenerationProviderError,
    GenerationTimeoutError,
    MalformedGenerationError,
    MissingApiKeyError,
    RateLimitError,
)
from app.generation.factory import create_generation_service, create_llm_client
from app.generation.fake import FakeLLMClient
from app.generation.gemini import GeminiLLMClient
from app.generation.models import REFUSAL_MESSAGE, AskResponse, Citation, RawAnswer
from app.generation.service import GroundedGenerationService

__all__ = [
    "REFUSAL_MESSAGE",
    "AskResponse",
    "Citation",
    "FakeLLMClient",
    "GeminiLLMClient",
    "GenerationError",
    "GenerationProviderError",
    "GenerationTimeoutError",
    "GroundedGenerationService",
    "LLMClient",
    "MalformedGenerationError",
    "MissingApiKeyError",
    "RateLimitError",
    "RawAnswer",
    "create_generation_service",
    "create_llm_client",
]

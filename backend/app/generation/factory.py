"""Factory functions for generation components based on application Settings."""

from app.config import Settings
from app.generation.base import LLMClient
from app.generation.fake import FakeLLMClient
from app.generation.gemini import GeminiLLMClient
from app.generation.service import GroundedGenerationService
from app.retrieval.factory import create_retrieval_service
from app.retrieval.service import RetrievalService


def create_llm_client(settings: Settings | None = None) -> LLMClient:
    """Create the configured LLM client instance."""
    settings = settings or Settings()

    if settings.generation_provider == "gemini":
        return GeminiLLMClient(
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_generation_model,
            timeout=settings.generation_timeout_seconds,
            max_retries=settings.generation_max_retries,
        )
    if settings.generation_provider == "fake":
        return FakeLLMClient(model_name="fake-generation-v1")

    raise ValueError(f"Unsupported GENERATION_PROVIDER: {settings.generation_provider}")


def create_generation_service(
    settings: Settings | None = None,
    *,
    retrieval_service: RetrievalService | None = None,
    llm_client: LLMClient | None = None,
) -> GroundedGenerationService:
    """Create the configured grounded generation service."""
    settings = settings or Settings()
    r_service = retrieval_service or create_retrieval_service(settings)
    client = llm_client or create_llm_client(settings)
    return GroundedGenerationService(
        retrieval_service=r_service,
        llm_client=client,
    )

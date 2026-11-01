"""API routes for subjects and grounded academic Q&A."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_generation_service, get_settings
from app.api.models import AskRequest, SubjectsResponse
from app.config import Settings
from app.generation.errors import (
    GenerationProviderError,
    GenerationTimeoutError,
    MissingApiKeyError,
    RateLimitError,
)
from app.generation.models import AskResponse
from app.generation.service import GroundedGenerationService
from app.retrieval.base import VectorFilter

router = APIRouter()


@router.get(
    "/subjects",
    response_model=SubjectsResponse,
    summary="List active academic subjects",
)
def list_subjects(
    settings: Annotated[Settings, Depends(get_settings)],
) -> SubjectsResponse:
    """Return the list of three or four approved academic subjects currently configured."""
    return SubjectsResponse(subjects=list(settings.subjects))


@router.post(
    "/ask",
    response_model=AskResponse,
    summary="Ask a source-grounded academic question",
)
def ask_question(
    request: AskRequest,
    settings: Annotated[Settings, Depends(get_settings)],
    service: Annotated[GroundedGenerationService, Depends(get_generation_service)],
) -> AskResponse:
    """Answer an academic question using dense retrieval and grounded generation.

    Validates optional filters and returns verifiable citations or exact refusal.
    """
    normalized_subject: str | None = None
    if request.subject is not None:
        req_sub = request.subject.strip()
        matched = next(
            (s for s in settings.subjects if s.casefold() == req_sub.casefold()),
            None,
        )
        if matched is None:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Subject '{request.subject}' is not one of the configured subjects: "
                    f"{', '.join(settings.subjects)}"
                ),
            )
        normalized_subject = matched

    filters = VectorFilter(
        subject=normalized_subject,
        doc_type=request.doc_type,
        unit=request.unit,
        year=request.year,
    )
    # A caller may request a stricter evidence gate, but cannot weaken the
    # configured minimum used to decide whether generation is justified.
    effective_threshold = request.score_threshold
    if effective_threshold is not None:
        effective_threshold = max(effective_threshold, settings.retrieval_score_threshold)

    try:
        return service.answer(
            query=request.query,
            filters=filters,
            top_k=request.top_k,
            score_threshold=effective_threshold,
        )
    except MissingApiKeyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Gemini API key is not configured on the server.",
        ) from exc
    except RateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail="Upstream generation rate limit exceeded. Please try again later.",
        ) from exc
    except GenerationTimeoutError as exc:
        raise HTTPException(
            status_code=504,
            detail="Upstream generation service timed out.",
        ) from exc
    except GenerationProviderError as exc:
        raise HTTPException(
            status_code=502,
            detail="Upstream generation provider encountered an error.",
        ) from exc

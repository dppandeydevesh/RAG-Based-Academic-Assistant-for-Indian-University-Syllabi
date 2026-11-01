"""API routes for authentication, subjects, and grounded academic Q&A."""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import (
    get_generation_service,
    get_settings,
)
from app.api.models import AskRequest, SubjectsResponse
from app.auth.deps import (
    get_user_store,
    require_student_or_admin,
)
from app.auth.hasher import verify_password
from app.auth.jwt import create_access_token
from app.auth.models import (
    AuthenticatedUser,
    LoginRequest,
    TokenResponse,
)
from app.auth.store import UserStore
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


@router.post(
    "/auth/login",
    response_model=TokenResponse,
    summary="Authenticate user and return signed JWT access token",
)
@router.post(
    "/auth/token",
    response_model=TokenResponse,
    summary="Authenticate user and return signed JWT access token (alias)",
)
@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate user and return signed JWT access token (alias)",
)
def login(
    request: LoginRequest,
    settings: Annotated[Settings, Depends(get_settings)],
    store: Annotated[UserStore, Depends(get_user_store)],
) -> TokenResponse:
    """Authenticate with username and password, returning a signed expiring JWT."""
    if not settings.jwt_secret or not settings.jwt_secret.strip():
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                "JWT secret is not configured on the server. Set JWT_SECRET in environment or .env."
            ),
        )

    user = store.get_user(request.username)
    if user is None or not verify_password(request.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    expires_delta = timedelta(minutes=settings.jwt_expire_minutes)
    token = create_access_token(
        username=user.username,
        role=user.role,
        secret_key=settings.jwt_secret,
        expires_delta=expires_delta,
        algorithm=settings.jwt_algorithm,
    )
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        role=user.role,
        expires_in=int(expires_delta.total_seconds()),
    )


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
    current_user: Annotated[AuthenticatedUser, Depends(require_student_or_admin)],
    settings: Annotated[Settings, Depends(get_settings)],
    service: Annotated[GroundedGenerationService, Depends(get_generation_service)],
) -> AskResponse:
    """Answer an academic question using dense retrieval and grounded generation.

    Requires a valid student or admin Bearer token.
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

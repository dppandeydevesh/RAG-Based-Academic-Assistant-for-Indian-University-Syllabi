"""API routes for authentication, subjects, grounded academic Q&A, and document ingestion."""

import os
import shutil
import tempfile
import threading
from contextlib import ExitStack
from datetime import timedelta
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError
from starlette.datastructures import UploadFile as StarletteUploadFile

from app.api.deps import (
    get_generation_service,
    get_index_pipeline,
    get_settings,
    refresh_runtime_bm25,
    resolve_override_pipeline,
)
from app.api.limits import login_limiter, question_slot, start_login_attempt
from app.api.models import AskRequest, IngestResponse, SubjectsResponse
from app.auth.deps import (
    get_user_store,
    require_admin,
    require_student_or_admin,
)
from app.auth.hasher import verify_dummy_password, verify_password
from app.auth.jwt import create_access_token
from app.auth.models import (
    AuthenticatedUser,
    LoginRequest,
    TokenResponse,
)
from app.auth.store import UserStore
from app.config import Settings, normalize_subject
from app.generation.errors import (
    GenerationProviderError,
    GenerationTimeoutError,
    MissingApiKeyError,
    RateLimitError,
)
from app.generation.models import AskResponse
from app.generation.service import GroundedGenerationService
from app.ingestion.errors import IngestionError
from app.ingestion.models import DocumentTags, DocumentType
from app.ingestion.pipeline import ingest_document
from app.retrieval.base import VectorFilter
from app.retrieval.errors import (
    EmbeddingProviderError,
    EmbeddingTimeoutError,
    IndexIncompatibilityError,
    RetrievalError,
)
from app.retrieval.errors import (
    MissingApiKeyError as RetrievalMissingApiKeyError,
)
from app.retrieval.errors import (
    RateLimitError as RetrievalRateLimitError,
)

router = APIRouter()

# Bound concurrent Argon2id verifications (64 MiB each) to prevent CPU/RAM exhaustion.
_LOGIN_SEMAPHORE = threading.Semaphore(2)
_BIDI_AND_CONTROL_CHARS = frozenset(
    {
        "\u200e",
        "\u200f",
        "\u202a",
        "\u202b",
        "\u202c",
        "\u202d",
        "\u202e",
        "\u2066",
        "\u2067",
        "\u2068",
        "\u2069",
    }
)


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
    http_request: Request,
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

    # Counted before hashing so parallel guesses cannot slip past the limit.
    attempt = start_login_attempt(http_request, request.username, settings)
    user = store.get_user(request.username)
    with _LOGIN_SEMAPHORE:
        if user is None:
            verify_dummy_password(request.password)
            password_ok = False
        else:
            password_ok = verify_password(request.password, user.password_hash)

    if user is None or not password_ok or user.disabled:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    login_limiter.release(attempt)
    expires_delta = timedelta(minutes=settings.jwt_expire_minutes)
    token = create_access_token(
        username=user.username,
        role=user.role,
        secret_key=settings.jwt_secret,
        expires_delta=expires_delta,
        algorithm=settings.jwt_algorithm,
        token_version=user.token_version,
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
        normalized_subject = normalize_subject(request.subject, settings.subjects)
        if normalized_subject is None:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Subject '{request.subject}' is not one of the configured subjects: "
                    f"{', '.join(settings.subjects)}"
                ),
            )

    filters = VectorFilter(
        subject=normalized_subject,
        allowed_subjects=None if normalized_subject is not None else settings.subjects,
        doc_type=request.doc_type,
        exclude_doc_types=(DocumentType.PYQ,) if request.doc_type is None else (),
        unit=request.unit,
        year=request.year,
    )
    pyq_filters = VectorFilter(
        subject=normalized_subject,
        allowed_subjects=None if normalized_subject is not None else settings.subjects,
        doc_type=DocumentType.PYQ,
        unit=request.unit,
        year=request.year,
    )
    # A caller may request a stricter evidence gate, but cannot weaken the
    # configured minimum used to decide whether generation is justified.
    effective_threshold = request.score_threshold
    if effective_threshold is not None:
        effective_threshold = max(effective_threshold, settings.retrieval_score_threshold)

    try:
        with question_slot(current_user.username, settings):
            return service.answer(
                query=request.query,
                filters=filters,
                pyq_filters=pyq_filters,
                top_k=request.top_k,
                score_threshold=effective_threshold,
            )
    except (MissingApiKeyError, RetrievalMissingApiKeyError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Gemini API key is not configured on the server.",
        ) from exc
    except (RateLimitError, RetrievalRateLimitError) as exc:
        raise HTTPException(
            status_code=429,
            detail="Upstream generation rate limit exceeded. Please try again later.",
        ) from exc
    except GenerationTimeoutError as exc:
        raise HTTPException(
            status_code=504,
            detail="Upstream generation service timed out.",
        ) from exc
    except EmbeddingTimeoutError as exc:
        raise HTTPException(
            status_code=504,
            detail="Upstream embedding service timed out.",
        ) from exc
    except IndexIncompatibilityError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        ) from exc
    except (GenerationProviderError, EmbeddingProviderError, RetrievalError) as exc:
        raise HTTPException(
            status_code=502,
            detail="Upstream provider encountered an error.",
        ) from exc


@router.post(
    "/ingest",
    response_model=IngestResponse,
    summary="Ingest and index an academic course document (admin only)",
)
async def ingest_document_route(
    request: Request,
    admin_user: Annotated[AuthenticatedUser, Depends(require_admin)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> IngestResponse:
    """Authenticate before parsing bounded multipart input, then ingest the upload."""
    max_bytes = settings.max_file_mb * 1024 * 1024
    content_length = request.headers.get("content-length")
    if content_length is None:
        raise HTTPException(
            status_code=status.HTTP_411_LENGTH_REQUIRED,
            detail="Content-Length is required for document uploads.",
        )
    try:
        request_bytes = int(content_length)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Content-Length header.",
        ) from exc
    # Allow bounded multipart framing and text fields around the configured file limit.
    if request_bytes < 0 or request_bytes > max_bytes + 64 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Upload request exceeds the maximum allowed size of {settings.max_file_mb} MB.",
        )

    try:
        form = await request.form(max_files=1, max_fields=4)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Malformed multipart upload.",
        ) from exc
    try:
        file = form.get("file")
        subject = form.get("subject")
        doc_type = form.get("doc_type")
        unit_value = form.get("unit")
        year_value = form.get("year")
        if not isinstance(file, StarletteUploadFile):
            raise HTTPException(status_code=422, detail="A file field is required.")
        if not isinstance(subject, str) or not isinstance(doc_type, str):
            raise HTTPException(
                status_code=422,
                detail="Subject and doc_type form fields are required.",
            )
        try:
            if unit_value not in (None, "") and not isinstance(unit_value, str):
                raise ValueError("unit must be a string")
            if year_value not in (None, "") and not isinstance(year_value, str):
                raise ValueError("year must be a string")
            unit = (
                int(unit_value.strip())
                if isinstance(unit_value, str) and unit_value.strip()
                else None
            )
            year = (
                int(year_value.strip())
                if isinstance(year_value, str) and year_value.strip()
                else None
            )
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=422,
                detail="Unit and year form fields must be integers.",
            ) from exc

        pipeline_override = request.app.dependency_overrides.get(get_index_pipeline)
        return await run_in_threadpool(
            _ingest_document,
            file=file,
            subject=subject,
            doc_type=doc_type,
            settings=settings,
            pipeline_override=pipeline_override,
            unit=unit,
            year=year,
        )
    finally:
        await form.close()


def _ingest_document(
    *,
    file: UploadFile,
    subject: str,
    doc_type: str,
    settings: Settings,
    pipeline_override: object = None,
    unit: int | None,
    year: int | None,
) -> IngestResponse:
    """Ingest and index a PDF or DOCX syllabus document with validated metadata.

    Protected endpoint requiring admin authentication.
    Streaming bounded upload enforcement, per-request isolated temp directory,
    idempotent manifest replacement, and thorough resource cleanup.
    """
    matched_subject = normalize_subject(subject, settings.subjects)
    if matched_subject is None:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Subject '{subject}' is not one of the configured subjects: "
                f"{', '.join(settings.subjects)}"
            ),
        )

    clean_doc_type = doc_type.strip().lower()
    try:
        doc_type_enum = DocumentType(clean_doc_type)
    except ValueError as exc:
        valid_types = ", ".join(t.value for t in DocumentType)
        raise HTTPException(
            status_code=400,
            detail=f"Invalid doc_type '{doc_type}'. Must be one of: {valid_types}.",
        ) from exc

    try:
        tags = DocumentTags(
            subject=matched_subject,
            doc_type=doc_type_enum,
            unit=unit,
            year=year,
        )
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid document tags: {exc}",
        ) from exc

    if file.filename is None or not file.filename.strip():
        raise HTTPException(
            status_code=400,
            detail="Uploaded file must have a filename.",
        )
    raw_filename = file.filename.strip()
    if len(raw_filename) > 255:
        raise HTTPException(
            status_code=400,
            detail="Filename is too long (maximum 255 characters).",
        )
    if "\\" in raw_filename:
        raise HTTPException(
            status_code=400,
            detail="Filename must not contain backslashes.",
        )
    if any(ord(ch) < 32 or ord(ch) == 127 or ch in _BIDI_AND_CONTROL_CHARS for ch in raw_filename):
        raise HTTPException(
            status_code=400,
            detail="Filename contains invalid characters.",
        )

    basename = os.path.basename(raw_filename)
    if not basename or basename in {".", ".."}:
        raise HTTPException(
            status_code=400,
            detail="Invalid filename.",
        )

    suffix = Path(basename).suffix.lower()
    if suffix not in {".pdf", ".docx"}:
        raise HTTPException(
            status_code=400,
            detail="Only .pdf and .docx documents are supported.",
        )

    stem = Path(basename).stem.strip(". ")
    if not stem:
        raise HTTPException(
            status_code=400,
            detail="Filename must have a name before the extension.",
        )

    sanitized_basename = f"{stem}{suffix}"

    temp_dir: str | None = None
    try:
        temp_dir = tempfile.mkdtemp(prefix="academic_ingest_")
        temp_path = Path(temp_dir) / sanitized_basename

        max_bytes = settings.max_file_mb * 1024 * 1024
        total_bytes = 0
        chunk_size = 64 * 1024  # 64 KiB
        with temp_path.open("wb") as out_stream:
            while True:
                chunk = file.file.read(chunk_size)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail=(
                            f"Uploaded file exceeds the maximum allowed "
                            f"size of {settings.max_file_mb} MB."
                        ),
                    )
                out_stream.write(chunk)

        if total_bytes == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file is empty (0 bytes).",
            )

        try:
            ingestion_result = ingest_document(
                path=temp_path,
                tags=tags,
                settings=settings,
                use_cache=True,
                force=False,
            )
        except IngestionError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        try:
            with ExitStack() as stack:
                if callable(pipeline_override):
                    index_pipeline = resolve_override_pipeline(pipeline_override, settings, stack)
                else:
                    pipeline_gen = get_index_pipeline(settings)
                    stack.callback(pipeline_gen.close)
                    index_pipeline = next(pipeline_gen)
                index_result = index_pipeline.index_document(ingestion_result)
        except RetrievalMissingApiKeyError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Gemini API key is not configured on the server.",
            ) from exc
        except RetrievalRateLimitError as exc:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Upstream embedding rate limit exceeded. Please try again later.",
            ) from exc
        except EmbeddingTimeoutError as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Upstream embedding service timed out.",
            ) from exc
        except IndexIncompatibilityError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc
        except (EmbeddingProviderError, RetrievalError) as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Upstream embedding provider encountered an error.",
            ) from exc

        if index_result.status in {"indexed", "replaced"}:
            refresh_runtime_bm25(settings)

        return IngestResponse(
            status=index_result.status,
            source_file=index_result.source_file,
            document_id=index_result.document_id,
            chunks_indexed=index_result.chunks_indexed,
            chunks_total=index_result.chunks_total,
            replaced_chunks=index_result.replaced_chunks,
            warnings=ingestion_result.warnings,
        )
    finally:
        try:
            file.file.close()
        except Exception:
            pass
        if temp_dir is not None:
            shutil.rmtree(temp_dir, ignore_errors=True)

"""FastAPI entry point wiring lifespan management, security headers, and API routes."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.deps import get_settings, inspect_index_storage, set_runtime_lifespan
from app.api.limits import BodySizeLimitMiddleware, validation_error_response
from app.api.routes import router as api_router
from app.auth.bootstrap import ensure_demo_admin, ensure_demo_student
from app.auth.store import UserStore
from app.config import Settings

_NO_STORE_PREFIXES = ("/auth", "/login", "/ask", "/ingest")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Provision optional demo access and manage shared runtime resources."""
    ensure_demo_student(get_settings())
    ensure_demo_admin(get_settings())
    set_runtime_lifespan(True)
    try:
        yield
    finally:
        set_runtime_lifespan(False)


app = FastAPI(
    title="G62 Academic Assistant",
    version="0.2.0",
    description="Local academic RAG assistant for Indian university syllabi.",
    lifespan=lifespan,
)
app.add_exception_handler(RequestValidationError, validation_error_response)
# Added before CORS so that rejections still carry CORS and security headers.
app.add_middleware(BodySizeLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(get_settings().cors_allowed_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Accept", "Authorization", "Content-Type"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
    """Attach baseline HTTP security headers and prevent caching sensitive API responses."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path.startswith(_NO_STORE_PREFIXES):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


# Mount local API routes for /auth, /subjects, /ask, and /ingest
app.include_router(api_router)


@app.get("/health")
async def health() -> dict[str, str]:
    """Report lightweight process liveness without claiming remote provider availability.

    Async so that it still responds when slow requests occupy every worker thread.
    """
    return {"status": "ok", "milestone": "complete", "rag_status": "configured"}


@app.get("/ready")
def ready(settings: Annotated[Settings, Depends(get_settings)]) -> JSONResponse:
    """Check storage/auth readiness and report whether indexed documents are present."""
    checks: dict[str, bool] = {
        "jwt_secret_configured": bool(settings.jwt_secret and settings.jwt_secret.strip()),
        "sqlite_reachable": False,
        "qdrant_path_exists": False,
        "index_metadata_reachable": False,
        "qdrant_reachable": False,
        "durable_store_reachable": False,
    }
    index = {
        "qdrant_points": 0,
        "durable_chunks": 0,
        "indexed_documents": 0,
        "indexed_chunks": 0,
    }
    try:
        store = UserStore(settings.sqlite_path)
        try:
            store.list_users()
        finally:
            store.close()
        checks["sqlite_reachable"] = True
    except Exception:
        checks["sqlite_reachable"] = False

    try:
        index = inspect_index_storage(settings)
        checks["qdrant_reachable"] = True
        checks["durable_store_reachable"] = bool(index["durable_store_reachable"])
        checks["qdrant_path_exists"] = (
            settings.qdrant_path == ":memory:" or settings.index_qdrant_path.exists()
        )
        checks["index_metadata_reachable"] = True
    except Exception:
        checks["qdrant_reachable"] = False

    mounted = (
        os.path.ismount(settings.persistent_data_dir)
        if settings.persistent_data_dir is not None
        else None
    )
    index_status = (
        "unavailable"
        if not checks["qdrant_reachable"]
        else "indexed"
        if index["qdrant_points"] > 0
        else "empty"
    )

    # Local Qdrant is valid for development but must not be reported as durable.
    readiness_checks = {
        key: value
        for key, value in checks.items()
        if key != "durable_store_reachable" or settings.vector_store_provider == "atlas"
    }
    is_ready = all(readiness_checks.values())
    return JSONResponse(
        status_code=status.HTTP_200_OK if is_ready else status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "status": "ready" if is_ready else "not_ready",
            "checks": checks,
            "storage": {
                "vector_store_provider": settings.vector_store_provider,
                "persistent_required": settings.require_persistent_storage,
                "persistent_mount_active": mounted,
            },
            "knowledge_base": {
                **index,
                "status": index_status,
            },
        },
    )

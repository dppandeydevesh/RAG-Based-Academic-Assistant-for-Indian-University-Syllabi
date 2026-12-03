"""FastAPI entry point wiring lifespan management, security headers, and API routes."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.deps import get_settings, set_runtime_lifespan
from app.api.routes import router as api_router
from app.auth.bootstrap import ensure_demo_student
from app.auth.store import UserStore
from app.config import Settings

_NO_STORE_PREFIXES = ("/auth", "/login", "/ask", "/ingest")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Provision optional demo access and manage shared runtime resources."""
    ensure_demo_student(get_settings())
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
def health() -> dict[str, str]:
    """Report lightweight process liveness without claiming remote provider availability."""
    return {"status": "ok", "milestone": "complete", "rag_status": "configured"}


@app.get("/ready")
def ready(settings: Annotated[Settings, Depends(get_settings)]) -> JSONResponse:
    """Check local database, Qdrant directory, and auth configuration readiness."""
    checks: dict[str, bool] = {
        "jwt_secret_configured": bool(settings.jwt_secret and settings.jwt_secret.strip()),
        "sqlite_reachable": False,
        "qdrant_path_exists": settings.qdrant_path == ":memory:" or settings.qdrant_path.exists(),
    }
    try:
        store = UserStore(settings.sqlite_path)
        try:
            store.list_users()
            checks["sqlite_reachable"] = True
        finally:
            store.close()
    except Exception:
        checks["sqlite_reachable"] = False

    is_ready = all(checks.values())
    return JSONResponse(
        status_code=status.HTTP_200_OK if is_ready else status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"status": "ready" if is_ready else "not_ready", "checks": checks},
    )

"""FastAPI entry point. Authenticated business routes follow in later milestones."""

from fastapi import FastAPI

from app.api.routes import router as api_router

app = FastAPI(
    title="G62 Academic Assistant",
    version="0.2.0",
    description="Local academic RAG assistant for Indian university syllabi.",
)

# Mount local API routes for /subjects and /ask
app.include_router(api_router)


@app.get("/health")
def health() -> dict[str, str]:
    """Report process liveness without implying retrieval/provider readiness."""
    return {"status": "ok", "milestone": "ingestion", "rag_status": "not_implemented"}

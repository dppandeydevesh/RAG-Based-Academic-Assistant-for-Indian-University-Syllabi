"""FastAPI entry point. Authenticated business routes follow in later milestones."""

from fastapi import FastAPI

app = FastAPI(title="G62 Academic Assistant", version="0.1.0")


@app.get("/health")
def health() -> dict[str, str]:
    """Report process liveness without implying retrieval/provider readiness."""
    return {"status": "ok", "milestone": "ingestion", "rag_status": "not_implemented"}


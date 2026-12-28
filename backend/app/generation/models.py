"""Structured data models for grounded answer generation and citations."""

from pydantic import BaseModel, ConfigDict, Field

from app.ingestion.models import DocumentType

REFUSAL_MESSAGE = "Not found in the provided sources"


class RawAnswer(BaseModel):
    """Raw structured answer produced by an LLM client before validation."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    answer: str
    cited_chunk_ids: list[str] = Field(default_factory=list)


class Citation(BaseModel):
    """Validated source citation resolved from stored chunk metadata.

    Score representations preserve explicit channel domains:
    - score: primary ranking score (fused RRF score in hybrid mode, or cosine in dense mode).
    - dense_score: cosine similarity score in [-1, 1] if retrieved by dense vector search;
      None for lexical-only hits (never fabricated).
    - bm25_score: BM25 score (> 0.0) if retrieved by lexical search; None for dense-only hits.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    chunk_id: str
    source_file: str
    doc_type: DocumentType
    year: int | None = None
    unit: int | None = None
    page: int
    page_kind: str
    snippet: str
    score: float | None = None
    dense_score: float | None = None
    bm25_score: float | None = None


class RelatedPYQ(BaseModel):
    """A verbatim, topic-matched exam question with its source citation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    question: str
    citation: Citation


class AskResponse(BaseModel):
    """Validated response for the academic ask pipeline."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    query: str
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    related_pyqs: list[RelatedPYQ] = Field(default_factory=list)
    refused: bool = False

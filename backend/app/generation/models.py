"""Structured data models for grounded answer generation and citations."""

from pydantic import BaseModel, ConfigDict, Field

REFUSAL_MESSAGE = "Not found in the provided sources"


class RawAnswer(BaseModel):
    """Raw structured answer produced by an LLM client before validation."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    answer: str
    cited_chunk_ids: list[str] = Field(default_factory=list)


class Citation(BaseModel):
    """Validated source citation resolved from stored chunk metadata."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    chunk_id: str
    source_file: str
    unit: int | None = None
    page: int
    page_kind: str
    snippet: str
    score: float | None = None


class AskResponse(BaseModel):
    """Validated response for the academic ask pipeline."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    query: str
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    refused: bool = False

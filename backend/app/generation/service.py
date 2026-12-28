"""Grounded answer service with separately verified citations and related PYQs."""

import logging

from app.generation.base import LLMClient
from app.generation.errors import MalformedGenerationError
from app.generation.models import (
    REFUSAL_MESSAGE,
    AskResponse,
    Citation,
    RawAnswer,
    RelatedPYQ,
)
from app.ingestion.models import DocumentType
from app.retrieval.base import SearchResult, VectorFilter
from app.retrieval.questions import extract_pyq_questions, question_matches_query
from app.retrieval.service import RetrievalService

logger = logging.getLogger(__name__)


class GroundedGenerationService:
    """Orchestrate answer retrieval, PYQ matching, and citation validation."""

    def __init__(
        self,
        retrieval_service: RetrievalService,
        llm_client: LLMClient,
    ) -> None:
        self.retrieval_service = retrieval_service
        self.llm_client = llm_client

    def close(self) -> None:
        """Release retrieval and LLM resources cleanly."""
        try:
            self.retrieval_service.close()
        finally:
            self.llm_client.close()

    def answer(
        self,
        query: str,
        *,
        filters: VectorFilter | None = None,
        pyq_filters: VectorFilter | None = None,
        top_k: int | None = None,
        score_threshold: float | None = None,
    ) -> AskResponse:
        """Answer from the main source set and return matching PYQs separately.

        When `filters` leaves PYQs out and the main sources give no answer, the
        retrieved PYQ passages are tried once as answer evidence before refusing.

        Every citation is resolved from a retrieved chunk. Related PYQs are exact
        question blocks from PYQ-tagged chunks and require lexical topic overlap.
        """
        cleaned_query = query.strip()
        if not cleaned_query:
            return AskResponse(query=query, answer=REFUSAL_MESSAGE, refused=True)

        pyq_chunks: list[SearchResult] = []
        if pyq_filters is not None:
            pyq_chunks = self.retrieval_service.retrieve(
                cleaned_query,
                top_k=min(top_k or 5, 10),
                filters=pyq_filters,
                score_threshold=score_threshold,
            )
        related_pyqs = self._match_related_pyqs(cleaned_query, pyq_chunks)

        retrieved_chunks = self.retrieval_service.retrieve(
            cleaned_query,
            top_k=top_k,
            filters=filters,
            score_threshold=score_threshold,
        )
        evidence_sets = [retrieved_chunks]
        # An explicit document-type filter must never be widened to PYQs.
        if filters is not None and DocumentType.PYQ in filters.exclude_doc_types:
            evidence_sets.append(pyq_chunks)

        for chunks in evidence_sets:
            if not chunks:
                continue
            try:
                raw_answer = self.llm_client.generate_raw_answer(cleaned_query, chunks)
            except MalformedGenerationError as exc:
                logger.warning("Generation output malformed; refusing question: %s", exc)
                break
            response = self._validate_and_build_response(
                query, raw_answer, chunks, related_pyqs=related_pyqs
            )
            if not response.refused:
                return response

        return AskResponse(
            query=query,
            answer=REFUSAL_MESSAGE,
            related_pyqs=related_pyqs,
            refused=True,
        )

    def _match_related_pyqs(self, query: str, results: list[SearchResult]) -> list[RelatedPYQ]:
        """Keep explicit PYQ question blocks only when their topic matches the query."""
        related: list[RelatedPYQ] = []
        seen_questions: set[str] = set()
        for result in results:
            citation = self._build_citation(result)
            for question in extract_pyq_questions(result.text):
                normalized = " ".join(question.casefold().split())
                if normalized in seen_questions or not question_matches_query(
                    query, question, subject=result.metadata.subject
                ):
                    continue
                seen_questions.add(normalized)
                related.append(RelatedPYQ(question=question, citation=citation))
                if len(related) >= 5:
                    return related
        return related

    def _validate_and_build_response(
        self,
        query: str,
        raw_answer: RawAnswer,
        retrieved_chunks: list[SearchResult],
        *,
        related_pyqs: list[RelatedPYQ] | None = None,
    ) -> AskResponse:
        trimmed_answer = raw_answer.answer.strip()
        normalized_refusal = REFUSAL_MESSAGE.casefold()
        normalized_answer = trimmed_answer.casefold().rstrip(".!")
        pyqs = related_pyqs or []

        if (
            not trimmed_answer
            or normalized_answer == normalized_refusal
            or not raw_answer.cited_chunk_ids
        ):
            return AskResponse(
                query=query,
                answer=REFUSAL_MESSAGE,
                related_pyqs=pyqs,
                refused=True,
            )

        chunk_map = {chunk.chunk_id: chunk for chunk in retrieved_chunks}
        citations: list[Citation] = []
        seen_chunk_ids: set[str] = set()
        for chunk_id in raw_answer.cited_chunk_ids:
            matched = chunk_map.get(chunk_id)
            if matched is None or chunk_id in seen_chunk_ids:
                logger.debug("Discarded unknown or unretrieved citation chunk: %s", chunk_id)
                continue
            seen_chunk_ids.add(chunk_id)
            citations.append(self._build_citation(matched))

        if not citations:
            return AskResponse(
                query=query,
                answer=REFUSAL_MESSAGE,
                related_pyqs=pyqs,
                refused=True,
            )

        return AskResponse(
            query=query,
            answer=trimmed_answer,
            citations=citations,
            related_pyqs=pyqs,
            refused=False,
        )

    @staticmethod
    def _build_citation(result: SearchResult) -> Citation:
        """Create page provenance directly from stored chunk metadata."""
        return Citation(
            chunk_id=result.chunk_id,
            source_file=result.metadata.source_file,
            doc_type=result.metadata.doc_type,
            year=result.metadata.year,
            unit=result.metadata.unit,
            page=result.metadata.page,
            page_kind=result.metadata.page_kind,
            snippet=result.text,
            score=result.score,
            dense_score=result.dense_score,
            bm25_score=result.bm25_score,
        )

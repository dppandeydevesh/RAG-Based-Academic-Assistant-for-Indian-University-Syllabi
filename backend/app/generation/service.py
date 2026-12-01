"""Grounded answer generation service enforcing source citation and refusal."""

import logging

from app.generation.base import LLMClient
from app.generation.errors import MalformedGenerationError
from app.generation.models import REFUSAL_MESSAGE, AskResponse, Citation, RawAnswer
from app.retrieval.base import SearchResult, VectorFilter
from app.retrieval.service import RetrievalService

logger = logging.getLogger(__name__)


class GroundedGenerationService:
    """Orchestrates retrieval and grounded generation with strict citation validation."""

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
        top_k: int | None = None,
        score_threshold: float | None = None,
    ) -> AskResponse:
        """Answer an academic question strictly from retrieved sources.

        Refuses with `Not found in the provided sources` if:
        - Retrieval returns no chunks above the score threshold.
        - The model explicitly abstains.
        - The model output is malformed.
        - The cited chunk IDs cannot be verified against retrieved chunks.
        """
        cleaned_query = query.strip()
        if not cleaned_query:
            return AskResponse(
                query=query,
                answer=REFUSAL_MESSAGE,
                citations=[],
                refused=True,
            )

        # 1. Retrieve candidate chunks matching filters and threshold
        retrieved_chunks = self.retrieval_service.retrieve(
            cleaned_query,
            top_k=top_k,
            filters=filters,
            score_threshold=score_threshold,
        )

        # Refuse immediately if no evidence is found
        if not retrieved_chunks:
            return AskResponse(
                query=query,
                answer=REFUSAL_MESSAGE,
                citations=[],
                refused=True,
            )

        # 2. Invoke LLM client with untrusted-data boundaries
        try:
            raw_answer = self.llm_client.generate_raw_answer(cleaned_query, retrieved_chunks)
        except MalformedGenerationError as exc:
            logger.warning("Generation output malformed; refusing question: %s", exc)
            return AskResponse(
                query=query,
                answer=REFUSAL_MESSAGE,
                citations=[],
                refused=True,
            )

        # 3. Validate answer and resolve citations
        return self._validate_and_build_response(query, raw_answer, retrieved_chunks)

    def _validate_and_build_response(
        self,
        query: str,
        raw_answer: RawAnswer,
        retrieved_chunks: list[SearchResult],
    ) -> AskResponse:
        trimmed_answer = raw_answer.answer.strip()
        normalized_refusal = REFUSAL_MESSAGE.casefold()
        normalized_answer = trimmed_answer.casefold().rstrip(".!")

        # Refuse when answer is blank, explicitly abstains without evidence, or has no citations.
        if (
            not trimmed_answer
            or normalized_answer == normalized_refusal
            or not raw_answer.cited_chunk_ids
        ):
            return AskResponse(
                query=query,
                answer=REFUSAL_MESSAGE,
                citations=[],
                refused=True,
            )

        # Build chunk lookup map for citation resolution
        chunk_map = {c.chunk_id: c for c in retrieved_chunks}
        verified_citations: list[Citation] = []
        seen_chunk_ids: set[str] = set()

        for cid in raw_answer.cited_chunk_ids:
            if cid in chunk_map and cid not in seen_chunk_ids:
                seen_chunk_ids.add(cid)
                matched = chunk_map[cid]
                verified_citations.append(
                    Citation(
                        chunk_id=matched.chunk_id,
                        source_file=matched.metadata.source_file,
                        unit=matched.metadata.unit,
                        page=matched.metadata.page,
                        page_kind=matched.metadata.page_kind,
                        snippet=matched.text,
                        score=matched.score,
                        dense_score=matched.dense_score,
                        bm25_score=matched.bm25_score,
                    )
                )
            else:
                # Discard unknown chunk ID without raising an error
                logger.debug("Discarded unknown or unretrieved chunk ID in citation: %s", cid)

        # If after resolving all cited IDs none are verified, refuse
        if not verified_citations:
            return AskResponse(
                query=query,
                answer=REFUSAL_MESSAGE,
                citations=[],
                refused=True,
            )

        return AskResponse(
            query=query,
            answer=trimmed_answer,
            citations=verified_citations,
            refused=False,
        )

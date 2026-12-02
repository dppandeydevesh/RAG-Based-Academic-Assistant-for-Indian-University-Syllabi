"""Explainable lexical reranking for hybrid retrieval results."""

import re
from collections.abc import Sequence
from typing import Protocol

from app.retrieval.base import SearchResult
from app.retrieval.bm25 import DEFAULT_STOPWORDS

_QUESTION_HEADING_RE = re.compile(r"^(?:question\s+\d+|q\d+\.?)\b", re.IGNORECASE)


class RerankerClient(Protocol):
    """Interface for reranking an already-retrieved candidate set."""

    def rerank(self, query: str, candidates: Sequence[SearchResult]) -> list[SearchResult]:
        """Return candidates in revised order while preserving retrieval scores."""
        ...


def _content_tokens(text: str) -> list[str]:
    return [
        token
        for token in re.findall(r"[a-z0-9]+", text.casefold())
        if len(token) > 1 and token not in DEFAULT_STOPWORDS
    ]


def _extract_question_blocks(text: str) -> list[str]:
    """Split a chunk into multi-line Question blocks for accurate PYQ matching."""
    blocks: list[str] = []
    current: list[str] = []
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if _QUESTION_HEADING_RE.match(stripped):
            if current:
                blocks.append(" ".join(current))
                current.clear()
            current.append(stripped)
        elif current:
            if not stripped:
                blocks.append(" ".join(current))
                current.clear()
            else:
                current.append(stripped)
    if current:
        blocks.append(" ".join(current))
    return blocks


class TermOverlapReranker:
    """Order candidates combining query-term overlap, PYQ question alignment, and RRF rank prior.

    This is a deterministic lexical heuristic, not a trained cross-encoder. It is
    intentionally small and dependency-free; evaluation must establish whether it
    helps a particular course corpus.
    """

    def rerank(self, query: str, candidates: Sequence[SearchResult]) -> list[SearchResult]:
        """Sort by composite overlap + rank prior while preserving retrieval scores."""
        if not candidates:
            return []

        query_tokens = _content_tokens(query)
        unique_query_tokens = set(query_tokens)
        if not unique_query_tokens:
            return list(candidates)

        normalized_query = " ".join(query_tokens)

        def rank_key(item: tuple[int, SearchResult]) -> tuple[float, float, int]:
            original_rank, candidate = item
            text_words = re.findall(r"[a-z0-9]+", candidate.text.casefold())
            text_token_set = set(text_words)
            coverage_ratio = len(unique_query_tokens & text_token_set) / len(unique_query_tokens)
            phrase_match = 1.0 if normalized_query in " ".join(text_words) else 0.0

            question_bonus = 0.0
            for block in _extract_question_blocks(candidate.text):
                block_tokens = set(re.findall(r"[a-z0-9]+", block.casefold()))
                block_cov = len(unique_query_tokens & block_tokens) / len(unique_query_tokens)
                if block_cov >= 0.5:
                    question_bonus = max(question_bonus, block_cov)

            rank_prior = 1.0 / (1.0 + 0.1 * original_rank)
            composite = (
                0.55 * coverage_ratio
                + 0.20 * phrase_match
                + 0.15 * question_bonus
                + 0.35 * rank_prior
            )
            return round(composite, 6), round(coverage_ratio, 6), -original_rank

        ranked = sorted(enumerate(candidates), key=rank_key, reverse=True)
        return [candidate for _, candidate in ranked]

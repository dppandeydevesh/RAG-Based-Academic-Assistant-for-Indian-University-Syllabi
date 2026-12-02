"""Reciprocal-rank fusion (RRF) for combining dense and sparse retrieval candidates."""

import logging
from collections.abc import Sequence

from app.retrieval.base import SearchResult

logger = logging.getLogger(__name__)

# Default Cormack et al. (SIGIR 2009) smoothing constant
DEFAULT_RRF_K: int = 60


def reciprocal_rank_fusion(
    ranked_lists: Sequence[Sequence[SearchResult]],
    *,
    k: int = DEFAULT_RRF_K,
    weights: Sequence[float] | None = None,
) -> list[SearchResult]:
    """Fuse multiple ranked candidate lists using 1-based Reciprocal Rank Fusion (RRF).

    Formula:
        RRF_Score(c) = sum_i( w_i * (1.0 / (k + rank_i(c))) )
        where rank_i(c) is the 1-based rank of chunk c in ranked list i (1, 2, ...).

    Tie-breaking behavior:
        Ties are resolved deterministically using a strict priority order:
        1. RRF score descending (higher fused score first)
        2. Minimum 1-based rank across channels ascending (rank 1 beats rank 2)
        3. Dense score descending (if present; else -1.0)
        4. BM25 score descending (if present; else 0.0)
        5. Chunk ID ascending (lexicographical string comparison)

    Preserves exact stored chunk text, document_id, and metadata provenance.
    """
    if not ranked_lists:
        return []

    if weights is not None and len(weights) != len(ranked_lists):
        raise ValueError(
            f"Weights length ({len(weights)}) does not match lists count ({len(ranked_lists)})"
        )

    # 1. Deduplicate within each channel and record 1-based ranks
    # chunk_id -> {
    #   "rrf_score": float,
    #   "best_rank": int,
    #   "dense_score": float,
    #   "bm25_score": float,
    #   "sample_result": SearchResult,
    # }
    candidates: dict[str, dict] = {}

    for list_idx, result_list in enumerate(ranked_lists):
        channel_weight = weights[list_idx] if weights is not None else 1.0
        seen_in_channel: set[str] = set()
        current_rank = 1

        for result in result_list:
            cid = result.chunk_id
            # Deduplicate multiple occurrences within the same channel list
            if cid in seen_in_channel:
                continue
            seen_in_channel.add(cid)

            # 1-based RRF contribution
            score_contribution = channel_weight * (1.0 / (k + current_rank))

            if cid not in candidates:
                candidates[cid] = {
                    "rrf_score": 0.0,
                    "best_rank": current_rank,
                    "dense_score": None,
                    "bm25_score": None,
                    "result": result,
                }

            entry = candidates[cid]
            entry["rrf_score"] += score_contribution
            if current_rank < entry["best_rank"]:
                entry["best_rank"] = current_rank

            # Record channel-specific scores if available (preserving nullable representation)
            if result.dense_score is not None:
                entry["dense_score"] = (
                    max(entry["dense_score"], result.dense_score)
                    if entry["dense_score"] is not None
                    else result.dense_score
                )
            if result.bm25_score is not None:
                entry["bm25_score"] = (
                    max(entry["bm25_score"], result.bm25_score)
                    if entry["bm25_score"] is not None
                    else result.bm25_score
                )

            current_rank += 1

    if not candidates:
        return []

    # 2. Sort candidates with explicit tie-breaking:
    # 1. RRF score descending
    # 2. Minimum 1-based rank across channels ascending
    # 3. Dense score presence (candidates with dense score rank before lexical-only)
    #    and dense score descending
    # 4. BM25 score presence and BM25 score descending
    # 5. Chunk ID ascending (lexicographical string comparison)
    sorted_entries = sorted(
        candidates.values(),
        key=lambda e: (
            -e["rrf_score"],
            e["best_rank"],
            e["dense_score"] is None,
            -e["dense_score"] if e["dense_score"] is not None else 0.0,
            e["bm25_score"] is None,
            -e["bm25_score"] if e["bm25_score"] is not None else 0.0,
            e["result"].chunk_id,
        ),
    )

    # 3. Construct fused SearchResult objects with explicit nullable channel scores
    fused: list[SearchResult] = []
    for entry in sorted_entries:
        base = entry["result"]
        fused.append(
            SearchResult(
                chunk_id=base.chunk_id,
                document_id=base.document_id,
                score=float(entry["rrf_score"]),
                text=base.text,
                metadata=base.metadata,
                dense_score=entry["dense_score"],
                bm25_score=entry["bm25_score"],
            )
        )

    return fused

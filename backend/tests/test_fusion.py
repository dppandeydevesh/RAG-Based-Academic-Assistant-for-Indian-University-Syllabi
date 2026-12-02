"""Tests for Reciprocal Rank Fusion (RRF) formula, tie stability, and provenance."""

import pytest
from app.ingestion.models import ChunkMetadata, DocumentType
from app.retrieval.base import SearchResult
from app.retrieval.fusion import reciprocal_rank_fusion


def _make_result(
    chunk_id: str,
    score: float,
    *,
    text: str = "Sample chunk text",
    dense_score: float | None = None,
    bm25_score: float | None = None,
) -> SearchResult:
    return SearchResult(
        chunk_id=chunk_id,
        document_id=f"doc_{chunk_id}",
        score=score,
        text=text,
        metadata=ChunkMetadata(
            source_file="test.pdf",
            page=1,
            page_kind="pdf_page",
            extraction="native",
            subject="Database Management Systems",
            doc_type=DocumentType.NOTES,
            unit=1,
            year=2026,
            topic="Topic A",
        ),
        dense_score=dense_score,
        bm25_score=bm25_score,
    )


def test_rrf_formula_mathematical_precision():
    # List 1 has c_both at rank 1, c_dense_only at rank 2
    list_dense = [
        _make_result("c_both", 0.90),
        _make_result("c_dense_only", 0.70),
    ]
    # List 2 has c_sparse_only at rank 1, c_both at rank 2
    list_sparse = [
        _make_result("c_sparse_only", 3.5, bm25_score=3.5),
        _make_result("c_both", 2.0, bm25_score=2.0),
    ]

    fused = reciprocal_rank_fusion([list_dense, list_sparse], k=60)
    assert len(fused) == 3

    # Expected 1-based RRF scores with k=60:
    # c_both: rank 1 in list 1 (1/61) + rank 2 in list 2 (1/62)
    expected_c_both = (1.0 / 61.0) + (1.0 / 62.0)
    # c_sparse_only: rank 1 in list 2 (1/61)
    expected_c_sparse = 1.0 / 61.0
    # c_dense_only: rank 2 in list 1 (1/62)
    expected_c_dense = 1.0 / 62.0

    scores_by_id = {r.chunk_id: r.score for r in fused}
    assert scores_by_id["c_both"] == pytest.approx(expected_c_both, rel=1e-6)
    assert scores_by_id["c_sparse_only"] == pytest.approx(expected_c_sparse, rel=1e-6)
    assert scores_by_id["c_dense_only"] == pytest.approx(expected_c_dense, rel=1e-6)

    # Ordering check: c_both > c_sparse_only > c_dense_only
    assert [r.chunk_id for r in fused] == ["c_both", "c_sparse_only", "c_dense_only"]


def test_rrf_reinforcement_dual_channel_beats_single():
    # Even if an item is rank 3 in both lists, it can beat a rank 2 item in only one list
    # rank 3 in both: 1/63 + 1/63 = 2/63 ≈ 0.031746
    # rank 2 in one: 1/62 ≈ 0.016129
    list1 = [
        _make_result("c1", 0.95),
        _make_result("c_single", 0.85),
        _make_result("c_dual", 0.75),
    ]
    list2 = [
        _make_result("c2", 4.0),
        _make_result("c3", 3.0),
        _make_result("c_dual", 2.0),
    ]

    fused = reciprocal_rank_fusion([list1, list2], k=60)
    fused_ids = [r.chunk_id for r in fused]

    idx_dual = fused_ids.index("c_dual")
    idx_single = fused_ids.index("c_single")
    # Dual-channel reinforced item must be ranked higher than single-channel item
    assert idx_dual < idx_single


def test_rrf_tie_breaking_is_deterministic_and_explicit():
    # Case 1: Same RRF score, different min_rank
    # Item A: rank 1 in list 1 (score = 1/61, min_rank = 1)
    # Item B: rank 1 in list 2 (score = 1/61, min_rank = 1)
    # Both have identical RRF score (1/61) and identical min_rank (1)
    # Dense score breaks tie: Item A (dense_score=0.8) beats Item B (dense_score=-1.0)
    res_a = _make_result("chunk_a", 0.8, dense_score=0.8)
    res_b = _make_result("chunk_b", 2.5, dense_score=None, bm25_score=2.5)

    fused1 = reciprocal_rank_fusion([[res_a], [res_b]], k=60)
    assert fused1[0].chunk_id == "chunk_a"
    assert fused1[0].dense_score == 0.8
    assert fused1[1].chunk_id == "chunk_b"
    assert fused1[1].dense_score is None  # Strictly None for lexical-only, never fabricated

    # Case 2: Identical scores and channel presence; chunk_id resolves lexicographically
    res_x = _make_result("chunk_x", 0.8, dense_score=0.8)
    res_y = _make_result("chunk_y", 0.8, dense_score=0.8)

    # In single channel, both at rank 1 in list 1: chunk_x < chunk_y
    fused2 = reciprocal_rank_fusion([[res_x], [res_y]], k=60)
    assert [r.chunk_id for r in fused2] == ["chunk_x", "chunk_y"]


def test_rrf_deduplicates_within_same_channel():
    # Channel contains duplicate chunk_1 at rank 1 and rank 3
    list_with_dupe = [
        _make_result("chunk_1", 0.9),
        _make_result("chunk_2", 0.8),
        _make_result("chunk_1", 0.7),
    ]

    fused = reciprocal_rank_fusion([list_with_dupe], k=60)
    # Only two unique chunks should be returned
    assert len(fused) == 2
    assert [r.chunk_id for r in fused] == ["chunk_1", "chunk_2"]
    # chunk_1 gets rank 1 score contribution (1/61), not doubled
    assert fused[0].score == pytest.approx(1.0 / 61.0)


def test_rrf_preserves_provenance_and_exact_text():
    orig_text = "Exact original text with mathematical symbols: ∀x ∈ S, f(x) ≥ 0."
    orig_meta = ChunkMetadata(
        source_file="lecture_notes.pdf",
        page=42,
        page_kind="pdf_page",
        extraction="native",
        subject="Database Management Systems",
        doc_type=DocumentType.NOTES,
        unit=3,
        year=2026,
        topic="Relational Calculus",
    )
    result = SearchResult(
        chunk_id="c_exact",
        document_id="doc_exact",
        score=0.88,
        text=orig_text,
        metadata=orig_meta,
        dense_score=0.88,
        bm25_score=None,
    )

    fused = reciprocal_rank_fusion([[result]], k=60)
    assert len(fused) == 1
    out = fused[0]
    assert out.chunk_id == "c_exact"
    assert out.document_id == "doc_exact"
    assert out.text == orig_text
    assert out.metadata.source_file == "lecture_notes.pdf"
    assert out.metadata.page == 42
    assert out.metadata.unit == 3
    assert out.dense_score == 0.88
    assert out.bm25_score is None


def test_rrf_empty_inputs_return_empty():
    assert reciprocal_rank_fusion([]) == []
    assert reciprocal_rank_fusion([[]]) == []
    assert reciprocal_rank_fusion([[], []]) == []


def test_rrf_custom_k_and_weights():
    res1 = _make_result("c1", 0.9)
    res2 = _make_result("c2", 0.8)

    # With k=10 and weights=[2.0, 1.0]
    fused = reciprocal_rank_fusion([[res1], [res2]], k=10, weights=[2.0, 1.0])
    # c1 is rank 1 in list 1: 2.0 * (1 / (10 + 1)) = 2/11 ≈ 0.181818
    # c2 is rank 1 in list 2: 1.0 * (1 / (10 + 1)) = 1/11 ≈ 0.090909
    assert fused[0].chunk_id == "c1"
    assert fused[0].score == pytest.approx(2.0 / 11.0)
    assert fused[1].chunk_id == "c2"
    assert fused[1].score == pytest.approx(1.0 / 11.0)


def test_rrf_invalid_weights_raises_error():
    res = _make_result("c1", 0.9)
    with pytest.raises(ValueError, match="Weights length"):
        reciprocal_rank_fusion([[res]], weights=[1.0, 2.0])

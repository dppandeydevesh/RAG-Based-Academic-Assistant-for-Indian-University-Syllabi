"""Unit tests for the explainable lexical reranker."""

from app.ingestion.models import ChunkMetadata, DocumentType
from app.retrieval.base import SearchResult
from app.retrieval.rerank import TermOverlapReranker


def _make_search_result(chunk_id: str, text: str, score: float = 0.5) -> SearchResult:
    return SearchResult(
        chunk_id=chunk_id,
        document_id="doc-1",
        score=score,
        text=text,
        metadata=ChunkMetadata(
            source_file="test.pdf",
            page=1,
            page_kind="pdf_page",
            extraction="native",
            subject="Agile Software Development",
            doc_type=DocumentType.NOTES,
            unit=1,
            year=2026,
            topic="Test Topic",
        ),
    )


def test_term_overlap_reranks_high_query_coverage_above_general_tokens():
    reranker = TermOverlapReranker()
    c1 = _make_search_result(
        "chk-1", "Agile methodologies involve team sprints and standup meetings."
    )
    c2 = _make_search_result(
        "chk-2", "The Agile Manifesto and its four core values define modern iterative principles."
    )
    c3 = _make_search_result(
        "chk-3", "DevOps and continuous deployment pipelines accelerate agile delivery."
    )

    results = reranker.rerank("What is Agile Manifesto and its four core values?", [c1, c2, c3])

    assert len(results) == 3
    # c2 contains the largest number of distinct query terms
    assert results[0].chunk_id == "chk-2"
    assert results[0].score == c2.score
    assert results[1].score == c1.score


def test_term_overlap_uses_question_context_as_tie_breaker():
    reranker = TermOverlapReranker()
    c1 = _make_search_result(
        "chk-1", "Section A discussion on software development and team organization."
    )
    c2 = _make_search_result(
        "chk-2",
        "Question 1 (4 Marks): Explain the four core values stated in the "
        "Agile Manifesto in detail.",
    )

    results = reranker.rerank("Agile Manifesto core values", [c1, c2])

    assert results[0].chunk_id == "chk-2"
    assert [result.score for result in results] == [c2.score, c1.score]


def test_term_overlap_handles_empty_candidates_and_queries():
    reranker = TermOverlapReranker()
    assert reranker.rerank("some query", []) == []

    c1 = _make_search_result("chk-1", "Some text")
    assert len(reranker.rerank("", [c1])) == 1

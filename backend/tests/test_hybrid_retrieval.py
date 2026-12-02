"""Tests for hybrid retrieval service (dense + BM25 + RRF) and grounded generation integration."""

from unittest.mock import MagicMock

from app.generation.models import REFUSAL_MESSAGE
from app.generation.service import GroundedGenerationService
from app.ingestion.models import Chunk, ChunkMetadata, DocumentType
from app.retrieval.base import SearchResult, VectorFilter
from app.retrieval.bm25 import BM25Retriever
from app.retrieval.fake import FakeEmbeddingClient
from app.retrieval.service import RetrievalService


def _make_chunk(
    chunk_id: str,
    text: str,
    *,
    subject: str = "Database Management Systems",
    unit: int = 1,
    page: int = 1,
) -> Chunk:
    return Chunk(
        id=chunk_id,
        document_id=f"doc_{chunk_id}",
        text=text,
        token_count=len(text.split()),
        metadata=ChunkMetadata(
            source_file="syllabus.pdf",
            page=page,
            page_kind="pdf_page",
            extraction="native",
            subject=subject,
            doc_type=DocumentType.NOTES,
            unit=unit,
            year=2026,
            topic="Core Topic",
        ),
    )


def test_hybrid_retrieval_combines_dense_and_sparse_candidates():
    c1 = _make_chunk(
        "c1", "Relational database primary keys uniquely identify tuples in a relation.", unit=1
    )
    c2 = _make_chunk("c2", "Database transaction management adheres to ACID properties.", unit=2)
    c3 = _make_chunk(
        "c3", "Computer network routing algorithms and packet switching protocols.", unit=1
    )

    bm25 = BM25Retriever([c1, c2, c3])
    mock_client = MagicMock()
    mock_client.embed_query.return_value = [0.1, 0.2, 0.3]

    mock_store = MagicMock()
    # Dense search returns c2 with high score, c1 with lower score
    mock_store.search.return_value = [
        SearchResult(
            chunk_id=c2.id,
            document_id=c2.document_id,
            score=0.85,
            text=c2.text,
            metadata=c2.metadata,
        ),
        SearchResult(
            chunk_id=c1.id,
            document_id=c1.document_id,
            score=0.45,
            text=c1.text,
            metadata=c1.metadata,
        ),
    ]

    service = RetrievalService(
        embedding_client=mock_client,
        vector_store=mock_store,
        bm25_retriever=bm25,
        default_top_k=5,
        score_threshold=0.35,
    )

    # Query for "primary keys relational"
    # BM25 will rank c1 first (exact keyword matches for primary, keys, relational)
    # Dense ranked c2 first (score 0.85) and c1 second (score 0.45)
    results = service.retrieve("primary keys relational")
    assert len(results) >= 2

    # c1 is rank 1 in BM25 (1/61) and rank 2 in dense (1/62) -> fused score = 1/61 + 1/62 ≈ 0.0325
    # c2 is rank 1 in dense (1/61) and not in BM25 -> fused score = 1/61 ≈ 0.0164
    assert results[0].chunk_id == "c1"
    assert results[0].dense_score == 0.45
    assert results[0].bm25_score is not None
    assert results[0].bm25_score > 0.0
    assert results[1].chunk_id == "c2"


def test_hybrid_evidence_gate_refuses_when_both_channels_have_no_evidence():
    c1 = _make_chunk("c1", "Relational database primary keys and normalization.")
    bm25 = BM25Retriever([c1])

    mock_client = MagicMock()
    mock_client.embed_query.return_value = [0.1, 0.2, 0.3]

    mock_store = MagicMock()
    # Dense search returns weak positive match below threshold (0.20 < 0.35)
    mock_store.search.return_value = [
        SearchResult(
            chunk_id=c1.id,
            document_id=c1.document_id,
            score=0.20,
            text=c1.text,
            metadata=c1.metadata,
        )
    ]

    service = RetrievalService(
        embedding_client=mock_client,
        vector_store=mock_store,
        bm25_retriever=bm25,
        score_threshold=0.35,
    )

    # Unsupported query with no lexical overlap
    results = service.retrieve("quantum gravity black holes")
    # Dense was gated out (0.20 < 0.35)
    # BM25 has zero overlap (score <= 0.0)
    # Both channels produce empty candidates -> returns []
    assert results == []


def test_hybrid_admits_strong_dense_candidate_with_no_lexical_overlap():
    c1 = _make_chunk("c1", "Relational database primary keys and normalization.")
    bm25 = BM25Retriever([c1])

    mock_client = MagicMock()
    mock_client.embed_query.return_value = [0.1, 0.2, 0.3]

    mock_store = MagicMock()
    # Dense search returns strong semantic match (0.80 >= 0.35)
    mock_store.search.return_value = [
        SearchResult(
            chunk_id=c1.id,
            document_id=c1.document_id,
            score=0.80,
            text=c1.text,
            metadata=c1.metadata,
        )
    ]

    service = RetrievalService(
        embedding_client=mock_client,
        vector_store=mock_store,
        bm25_retriever=bm25,
        score_threshold=0.35,
    )

    # Conceptual rephrase with no keyword overlap
    results = service.retrieve("unique tuple identification constraint")
    # Dense passes gate (0.80 >= 0.35); BM25 has 0 matches
    assert len(results) == 1
    assert results[0].chunk_id == "c1"
    assert results[0].dense_score == 0.80
    assert results[0].bm25_score is None


def test_hybrid_admits_lexical_match_when_dense_score_is_subthreshold():
    c1 = _make_chunk("c1", "Relational database primary key uniquely identifies tuples.")
    bm25 = BM25Retriever([c1])

    mock_client = MagicMock()
    mock_client.embed_query.return_value = [0.1, 0.2, 0.3]

    mock_store = MagicMock()
    # Dense match is subthreshold (0.10 < 0.35)
    mock_store.search.return_value = [
        SearchResult(
            chunk_id=c1.id,
            document_id=c1.document_id,
            score=0.10,
            text=c1.text,
            metadata=c1.metadata,
        )
    ]

    service = RetrievalService(
        embedding_client=mock_client,
        vector_store=mock_store,
        bm25_retriever=bm25,
        score_threshold=0.35,
    )

    # Exact keyword query: BM25 matches with score > 0
    results = service.retrieve("primary key")
    # Dense is gated out (0.10 < 0.35), but BM25 lexical evidence admits c1
    assert len(results) == 1
    assert results[0].chunk_id == "c1"
    assert results[0].bm25_score is not None
    assert results[0].bm25_score > 0.0
    # Crucial domain assertion: dense score is strictly None, never fabricated
    assert results[0].dense_score is None


def test_cosine_threshold_not_applied_to_rrf_and_no_fabrication_for_lexical():
    """Verify explicit score domains:

    1. Dense cosine threshold (0.35) is NOT applied to RRF scores (which are ~0.016).
    2. Lexical-only candidates qualify via BM25 score > 0 with dense_score=None.
    3. Citations carry nullable channel scores without fabrication.
    """
    c_lex = _make_chunk("c_lex", "Specialized acronym DBMS normalization BCNF.")
    bm25 = BM25Retriever([c_lex])

    mock_client = MagicMock()
    mock_client.embed_query.return_value = [0.1, 0.2, 0.3]

    # Dense channel returns zero hits above threshold
    mock_store = MagicMock()
    mock_store.search.return_value = []

    service = RetrievalService(
        embedding_client=mock_client,
        vector_store=mock_store,
        bm25_retriever=bm25,
        score_threshold=0.35,  # Provisional dense cosine threshold
    )

    results = service.retrieve("BCNF")
    assert len(results) == 1
    hit = results[0]

    # RRF score is ~0.01639, far below the 0.35 cosine threshold
    assert hit.score < 0.35
    assert hit.bm25_score is not None
    assert hit.bm25_score > 0.0
    # Dense score is explicitly None (never fabricated as 0.0, -1.0, or pseudo-cosine)
    assert hit.dense_score is None

    # Verify citation preservation in GroundedGenerationService
    from app.generation.models import RawAnswer

    mock_llm = MagicMock()
    mock_llm.generate_raw_answer.return_value = RawAnswer(
        answer="BCNF stands for Boyce-Codd Normal Form.",
        cited_chunk_ids=["c_lex"],
    )
    gen_service = GroundedGenerationService(retrieval_service=service, llm_client=mock_llm)
    resp = gen_service.answer("What is BCNF?")

    assert resp.refused is False
    assert len(resp.citations) == 1
    cit = resp.citations[0]
    assert cit.chunk_id == "c_lex"
    assert cit.score == hit.score
    assert cit.dense_score is None  # Public citation contract is explicit and non-fabricated
    assert cit.bm25_score == hit.bm25_score


def test_hybrid_applies_metadata_filters_to_both_channels():
    c1_u1 = _make_chunk("c1_u1", "Relational keys in DBMS", unit=1)
    c2_u2 = _make_chunk("c2_u2", "Relational keys in DBMS", unit=2)

    bm25 = BM25Retriever([c1_u1, c2_u2])
    mock_client = MagicMock()
    mock_client.embed_query.return_value = [0.1, 0.2, 0.3]

    mock_store = MagicMock()
    # Mock store forwards filter to search
    mock_store.search.return_value = [
        SearchResult(
            chunk_id=c1_u1.id,
            document_id=c1_u1.document_id,
            score=0.75,
            text=c1_u1.text,
            metadata=c1_u1.metadata,
        )
    ]

    service = RetrievalService(
        embedding_client=mock_client,
        vector_store=mock_store,
        bm25_retriever=bm25,
        score_threshold=0.35,
    )

    filters = VectorFilter(unit=1)
    results = service.retrieve("relational keys", filters=filters)

    # Both channels must filter out c2_u2 (which is unit 2)
    assert len(results) == 1
    assert results[0].chunk_id == "c1_u1"
    assert results[0].metadata.unit == 1


def test_hybrid_generation_end_to_end_grounding_and_refusal():
    c1 = _make_chunk(
        "c_pk",
        "UNIT I: Relational data\nTopic: Keys\nIn the fictional CampusLab database, "
        "Student has primary key student_id.",
        unit=1,
    )
    bm25 = BM25Retriever([c1])
    client = FakeEmbeddingClient(dimension=16)

    mock_store = MagicMock()
    mock_store.search.return_value = [
        SearchResult(
            chunk_id=c1.id,
            document_id=c1.document_id,
            score=0.82,
            text=c1.text,
            metadata=c1.metadata,
        )
    ]

    retrieval_service = RetrievalService(
        embedding_client=client,
        vector_store=mock_store,
        bm25_retriever=bm25,
        score_threshold=0.35,
    )

    # Fake LLM client returns answer citing c_pk
    mock_llm = MagicMock()
    from app.generation.models import RawAnswer

    mock_llm.generate_raw_answer.return_value = RawAnswer(
        answer="According to the sources, the primary key of Student is student_id.",
        cited_chunk_ids=["c_pk"],
    )

    generation_service = GroundedGenerationService(
        retrieval_service=retrieval_service,
        llm_client=mock_llm,
    )

    # 1. Supported question returns grounded answer with citation
    response = generation_service.answer("What is the primary key of Student?")
    assert response.refused is False
    assert "student_id" in response.answer
    assert len(response.citations) == 1
    citation = response.citations[0]
    assert citation.chunk_id == "c_pk"
    assert citation.source_file == "syllabus.pdf"
    assert citation.unit == 1
    assert citation.page == 1

    # 2. Unsupported question where both channels fail returns exact refusal
    # Mock store returns subthreshold match for unsupported topic
    mock_store.search.return_value = [
        SearchResult(
            chunk_id=c1.id,
            document_id=c1.document_id,
            score=0.15,
            text=c1.text,
            metadata=c1.metadata,
        )
    ]
    refusal_response = generation_service.answer("What is quantum gravity?")
    assert refusal_response.refused is True
    assert refusal_response.answer == REFUSAL_MESSAGE
    assert refusal_response.citations == []


def test_refresh_bm25_reloads_chunks_from_vector_store():
    c1 = _make_chunk("c1", "Initial chunk text")
    c2 = _make_chunk("c2", "Added after indexing")

    mock_store = MagicMock()
    mock_store.scroll_chunks.return_value = [c1, c2]

    retriever = BM25Retriever([c1])
    assert retriever.corpus_size == 1

    service = RetrievalService(
        embedding_client=MagicMock(),
        vector_store=mock_store,
        bm25_retriever=retriever,
    )

    count = service.refresh_bm25()
    assert count == 2
    assert retriever.corpus_size == 2
    mock_store.scroll_chunks.assert_called_once()


def test_bm25_handles_punctuation_only_chunks_without_zero_division():
    punct_chunk = _make_chunk("c-punct", "--- ... :::")
    retriever = BM25Retriever([punct_chunk])
    assert retriever.corpus_size == 1
    assert retriever.search("McCulloch") == []


def test_lexical_evidence_gate_rejects_single_boilerplate_word_match():
    mgmt_chunk = _make_chunk(
        "c-mgmt",
        "UNIT I: Principles of Management\nPlanning, organizing, staffing, leading, controlling.",
        subject="Industrial Management",
    )
    bm25 = BM25Retriever([mgmt_chunk])
    mock_embed = MagicMock()
    mock_embed.embed_query.return_value = [0.1, 0.2]
    mock_store = MagicMock()
    mock_store.search.return_value = []

    service = RetrievalService(
        embedding_client=mock_embed,
        vector_store=mock_store,
        bm25_retriever=bm25,
        score_threshold=0.35,
    )
    # Only "management" (1 of 4 content terms) overlaps; must be rejected cleanly.
    results = service.retrieve("What is the atomic mass of uranium in management?")
    assert results == []


def test_reranker_handles_multiline_question_blocks_and_cache_discards_non_dict(tmp_path):
    from app.retrieval.cache import EmbeddingCache
    from app.retrieval.rerank import TermOverlapReranker

    c1 = _make_chunk("c1", "Question 1:\nCalculate Break-Even Point using fixed and variable cost.")
    c2 = _make_chunk("c2", "General unit syllabus outline mentioning cost once.")
    r1 = SearchResult(
        chunk_id=c1.id,
        document_id=c1.document_id,
        score=0.5,
        text=c1.text,
        metadata=c1.metadata,
    )
    r2 = SearchResult(
        chunk_id=c2.id,
        document_id=c2.document_id,
        score=0.6,
        text=c2.text,
        metadata=c2.metadata,
    )
    reranked = TermOverlapReranker().rerank(
        "Calculate Break-Even Point fixed variable cost",
        [r2, r1],
    )
    assert [r.chunk_id for r in reranked] == ["c1", "c2"]

    cache = EmbeddingCache(tmp_path / "emb_cache")
    (cache.cache_dir / "bad.json").write_text("[]", encoding="utf-8")
    assert cache.get("bad") is None
    assert not (cache.cache_dir / "bad.json").exists()

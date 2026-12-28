"""Tests for BM25 tokenization, IDF smoothing, ranking, and metadata filtering."""

from app.ingestion.models import Chunk, ChunkMetadata, DocumentType
from app.retrieval.base import VectorFilter
from app.retrieval.bm25 import BM25Retriever, tokenize


def _make_test_chunk(
    chunk_id: str,
    text: str,
    *,
    subject: str = "Database Management Systems",
    doc_type: DocumentType = DocumentType.NOTES,
    unit: int = 1,
    year: int = 2026,
    source_file: str = "test.pdf",
    page: int = 1,
) -> Chunk:
    return Chunk(
        id=chunk_id,
        document_id=f"doc_{chunk_id}",
        text=text,
        token_count=len(text.split()),
        metadata=ChunkMetadata(
            source_file=source_file,
            page=page,
            page_kind="pdf_page",
            extraction="native",
            subject=subject,
            doc_type=doc_type,
            unit=unit,
            year=year,
            topic="Test Topic",
        ),
    )


def test_tokenize_removes_stopwords_and_lowercases():
    tokens = tokenize("What is a Primary Key in relational databases?")
    assert "primary" in tokens
    assert "key" in tokens
    assert "relational" in tokens
    assert "databases" in tokens
    assert "what" not in tokens
    assert "is" not in tokens
    assert "a" not in tokens
    assert "in" not in tokens


def test_tokenize_preserves_query_if_all_stopwords():
    # If query is purely stopwords, it should not produce an empty token list
    tokens = tokenize("what is this")
    assert tokens == ["what", "is", "this"]


def test_tokenize_without_stopword_removal():
    tokens = tokenize("What is a transaction?", remove_stopwords=False)
    assert tokens == ["what", "is", "a", "transaction"]


def test_bm25_empty_corpus_returns_empty():
    retriever = BM25Retriever([])
    assert retriever.corpus_size == 0
    results = retriever.search("primary key")
    assert results == []


def test_bm25_empty_query_returns_empty():
    chunk = _make_test_chunk("c1", "Relational database primary keys uniquely identify rows.")
    retriever = BM25Retriever([chunk])
    assert retriever.search("") == []
    assert retriever.search("   ") == []


def test_bm25_single_chunk_positive_score_for_match():
    # SafeBM25Okapi must produce a strictly positive score even for N=1 corpus
    chunk = _make_test_chunk("c1", "Relational database primary keys uniquely identify rows.")
    retriever = BM25Retriever([chunk])
    assert retriever.corpus_size == 1

    results = retriever.search("primary key")
    assert len(results) == 1
    assert results[0].chunk_id == "c1"
    assert results[0].score > 0.0
    assert results[0].bm25_score > 0.0
    assert results[0].text == chunk.text
    assert results[0].metadata.subject == "Database Management Systems"


def test_bm25_ranking_by_term_frequency_and_relevance():
    c1 = _make_test_chunk("c1", "Operating systems manage CPU scheduling, memory, and devices.")
    c2 = _make_test_chunk(
        "c2",
        "A relational database uses primary key and foreign key constraints. "
        "The primary key uniquely identifies tuples.",
    )
    c3 = _make_test_chunk(
        "c3", "Computer networks routing algorithms and packet switching protocols."
    )

    retriever = BM25Retriever([c1, c2, c3])
    results = retriever.search("primary key constraints")

    assert len(results) >= 1
    # c2 must be ranked first because it contains multiple matches for primary, key, and constraints
    assert results[0].chunk_id == "c2"
    assert results[0].score > 0.0


def test_bm25_no_lexical_overlap_returns_empty():
    c1 = _make_test_chunk("c1", "Relational database normalization 1NF 2NF 3NF.")
    c2 = _make_test_chunk("c2", "Transaction processing and ACID properties.")

    retriever = BM25Retriever([c1, c2])
    # Quantum gravity has zero overlap with database chunks
    results = retriever.search("quantum gravity black holes")
    assert results == []


def test_bm25_filters_by_metadata():
    c_dbms_u1 = _make_test_chunk(
        "c_dbms_u1",
        "Database normalization 1NF 2NF 3NF BCNF",
        subject="Database Management Systems",
        unit=1,
    )
    c_dbms_u2 = _make_test_chunk(
        "c_dbms_u2",
        "Database transaction ACID properties",
        subject="Database Management Systems",
        unit=2,
    )
    c_os = _make_test_chunk(
        "c_os",
        "Operating system process scheduling algorithms",
        subject="Operating Systems",
        unit=1,
    )

    retriever = BM25Retriever([c_dbms_u1, c_dbms_u2, c_os])

    # Filter by subject: only DBMS
    res_dbms = retriever.search(
        "database", filters=VectorFilter(subject="Database Management Systems")
    )
    assert len(res_dbms) == 2
    assert {r.chunk_id for r in res_dbms} == {"c_dbms_u1", "c_dbms_u2"}

    # Filter by subject + unit: only Unit 2
    res_u2 = retriever.search(
        "database",
        filters=VectorFilter(subject="Database Management Systems", unit=2),
    )
    assert len(res_u2) == 1
    assert res_u2[0].chunk_id == "c_dbms_u2"

    # Filter by doc_type mismatch
    res_mismatch = retriever.search(
        "database",
        filters=VectorFilter(doc_type=DocumentType.SYLLABUS),
    )
    assert len(res_mismatch) == 0

    pyq = _make_test_chunk(
        "c_pyq",
        "Question 1: Explain normalization.",
        doc_type=DocumentType.PYQ,
    )
    notes = _make_test_chunk("c_notes", "Explain normalization forms.")
    split_retriever = BM25Retriever([pyq, notes])
    answer_results = split_retriever.search(
        "normalization",
        filters=VectorFilter(exclude_doc_types=(DocumentType.PYQ,)),
    )
    assert [result.chunk_id for result in answer_results] == ["c_notes"]


def test_bm25_reindexing_chunks():
    retriever = BM25Retriever()
    assert retriever.corpus_size == 0
    assert retriever.search("database") == []

    c1 = _make_test_chunk("c1", "Database normalization forms")
    count = retriever.index_chunks([c1])
    assert count == 1
    assert retriever.corpus_size == 1

    results = retriever.search("normalization")
    assert len(results) == 1
    assert results[0].chunk_id == "c1"

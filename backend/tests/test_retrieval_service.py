"""Tests for dense retrieval service."""

from unittest.mock import MagicMock

from app.ingestion.models import Chunk, ChunkMetadata, DocumentType
from app.retrieval.base import SearchResult, VectorFilter
from app.retrieval.fake import FakeEmbeddingClient
from app.retrieval.qdrant import QdrantVectorStore
from app.retrieval.service import RetrievalService


def _make_sample_chunk(
    chunk_id: str,
    text: str,
    subject: str = "Database Management Systems",
    unit: int = 1,
    page: int = 1,
) -> Chunk:
    return Chunk(
        id=chunk_id,
        document_id="doc-1",
        text=text,
        token_count=len(text.split()),
        metadata=ChunkMetadata(
            source_file="sample.pdf",
            page=page,
            page_kind="pdf_page",
            extraction="native",
            subject=subject,
            doc_type=DocumentType.NOTES,
            unit=unit,
            year=2026,
            topic="Test Topic",
        ),
    )


def test_retrieval_service_uses_query_task_and_forwards_filters():
    mock_client = MagicMock()
    mock_client.embed_query.return_value = [0.1, 0.2, 0.3]

    mock_store = MagicMock()
    mock_chunk = _make_sample_chunk("cid-1", "Relational algebra details")
    mock_store.search.return_value = [
        SearchResult(
            chunk_id=mock_chunk.id,
            document_id=mock_chunk.document_id,
            score=0.85,
            text=mock_chunk.text,
            metadata=mock_chunk.metadata,
        )
    ]

    service = RetrievalService(
        embedding_client=mock_client,
        vector_store=mock_store,
        default_top_k=5,
        score_threshold=0.5,
    )

    filters = VectorFilter(subject="Database Management Systems", unit=1)
    results = service.retrieve("What is relational algebra?", top_k=3, filters=filters)

    mock_client.embed_query.assert_called_once_with("What is relational algebra?")
    mock_store.search.assert_called_once_with([0.1, 0.2, 0.3], top_k=3, filters=filters)
    assert len(results) == 1
    assert results[0].chunk_id == "cid-1"
    assert results[0].text == "Relational algebra details"
    assert results[0].metadata.unit == 1


def test_retrieval_service_threshold_filtering():
    client = FakeEmbeddingClient(dimension=16)
    store = MagicMock()

    meta = ChunkMetadata(
        source_file="test.pdf",
        page=1,
        page_kind="pdf_page",
        extraction="native",
        subject="Database Management Systems",
        doc_type=DocumentType.NOTES,
    )

    store.search.return_value = [
        SearchResult(
            chunk_id="high-score",
            document_id="d1",
            score=0.75,
            text="High matching text",
            metadata=meta,
        ),
        SearchResult(
            chunk_id="borderline-score",
            document_id="d2",
            score=0.40,
            text="Medium matching text",
            metadata=meta,
        ),
        SearchResult(
            chunk_id="low-score",
            document_id="d3",
            score=0.15,
            text="Low matching text",
            metadata=meta,
        ),
    ]

    # Uses uncalibrated provisional default threshold 0.35
    service = RetrievalService(
        embedding_client=client,
        vector_store=store,
        default_top_k=5,
        score_threshold=0.35,
    )

    # Gating assertion: score >= 0 is not enough evidence by itself.
    # low-score has score=0.15 (> 0.0), but is gated out because it is below 0.35.
    res = service.retrieve("query")
    assert [r.chunk_id for r in res] == ["high-score", "borderline-score"]

    # Explicit threshold 0.50 excludes borderline-score (0.40) as well
    res_strict = service.retrieve("query", score_threshold=0.50)
    assert [r.chunk_id for r in res_strict] == ["high-score"]

    # Explicit threshold 0.80 excludes all candidates
    res_none = service.retrieve("query", score_threshold=0.80)
    assert res_none == []


def test_positive_score_below_uncalibrated_threshold_is_gated():
    client = FakeEmbeddingClient(dimension=16)
    store = MagicMock()
    meta = ChunkMetadata(
        source_file="test.pdf",
        page=1,
        page_kind="pdf_page",
        extraction="native",
        subject="Database Management Systems",
        doc_type=DocumentType.NOTES,
    )
    # A positive cosine score of 0.20 is non-orthogonal but below 0.35
    store.search.return_value = [
        SearchResult(
            chunk_id="weak-positive",
            document_id="d1",
            score=0.20,
            text="Weak matching text",
            metadata=meta,
        )
    ]
    service = RetrievalService(
        embedding_client=client,
        vector_store=store,
        default_top_k=5,
        score_threshold=0.35,
    )
    assert service.retrieve("query") == []


def test_retrieval_service_empty_query():
    mock_client = MagicMock()
    mock_store = MagicMock()
    service = RetrievalService(embedding_client=mock_client, vector_store=mock_store)

    assert service.retrieve("") == []
    assert service.retrieve("   ") == []
    mock_client.embed_query.assert_not_called()
    mock_store.search.assert_not_called()


def test_retrieval_service_integration_with_fake_embeddings_and_qdrant(tmp_path):
    client = FakeEmbeddingClient(dimension=16)
    store = QdrantVectorStore(path=tmp_path / "qdrant", dimension=16)

    c1 = _make_sample_chunk("c1", "Database normalization forms 1NF 2NF 3NF", unit=1)
    c2 = _make_sample_chunk("c2", "Transaction ACID properties", unit=2)
    v1 = client.embed_texts([c1.text])[0]
    v2 = client.embed_texts([c2.text])[0]
    store.upsert([c1, c2], [v1, v2])

    service = RetrievalService(
        embedding_client=client,
        vector_store=store,
        default_top_k=2,
        score_threshold=-1.0,  # Allow all for deterministic FakeEmbedding similarity
    )

    # Search with unit 1 filter
    unit1_results = service.retrieve("normalization", filters=VectorFilter(unit=1))
    assert len(unit1_results) == 1
    assert unit1_results[0].chunk_id == "c1"
    assert unit1_results[0].metadata.unit == 1

    # Search with unit 2 filter
    unit2_results = service.retrieve("transaction", filters=VectorFilter(unit=2))
    assert len(unit2_results) == 1
    assert unit2_results[0].chunk_id == "c2"
    assert unit2_results[0].metadata.unit == 2

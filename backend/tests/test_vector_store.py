"""Tests for Qdrant local persistence, reopening, schema verification, and filter isolation."""

from pathlib import Path

import pytest
from app.ingestion.models import Chunk, ChunkMetadata, DocumentType
from app.retrieval.base import VectorFilter
from app.retrieval.errors import IndexIncompatibilityError
from app.retrieval.qdrant import QdrantVectorStore, chunk_id_to_point_id


def make_dummy_chunk(
    chunk_id: str,
    subject: str = "Database Management Systems",
    doc_type: DocumentType = DocumentType.NOTES,
    unit: int = 1,
    year: int = 2026,
    text: str = "Dummy text",
) -> Chunk:
    meta = ChunkMetadata(
        subject=subject,
        doc_type=doc_type,
        unit=unit,
        year=year,
        source_file="sample.pdf",
        page=1,
        page_kind="pdf_page",
        extraction="native",
        topic=None,
    )
    return Chunk(
        id=chunk_id,
        document_id="doc_" + chunk_id,
        text=text,
        token_count=10,
        metadata=meta,
    )


def test_chunk_id_uuid5_mapping_is_deterministic():
    cid = "a" * 64
    pid1 = chunk_id_to_point_id(cid)
    pid2 = chunk_id_to_point_id(cid)
    assert pid1 == pid2
    assert len(pid1) == 36  # UUID format


def test_qdrant_persistence_and_reopening(tmp_path: Path):
    db_path = tmp_path / "qdrant_data"
    dim = 4

    # 1. Open store, insert chunks, and close
    store1 = QdrantVectorStore(path=db_path, collection_name="test_col", dimension=dim)
    chunk1 = make_dummy_chunk("c1", text="First chunk")
    chunk2 = make_dummy_chunk("c2", text="Second chunk")
    vec1 = [1.0, 0.0, 0.0, 0.0]
    vec2 = [0.0, 1.0, 0.0, 0.0]

    inserted = store1.upsert([chunk1, chunk2], [vec1, vec2])
    assert inserted == 2
    assert store1.count() == 2
    store1.close()

    # 2. Reopen store from same path without re-inserting
    store2 = QdrantVectorStore(path=db_path, collection_name="test_col", dimension=dim)
    assert store2.count() == 2

    # Query reopened store
    results = store2.search([1.0, 0.0, 0.0, 0.0], top_k=1)
    assert len(results) == 1
    assert results[0].chunk_id == "c1"
    assert results[0].text == "First chunk"
    store2.close()


def test_qdrant_dimension_incompatibility_raises_error(tmp_path: Path):
    db_path = tmp_path / "qdrant_mismatch"
    store1 = QdrantVectorStore(path=db_path, collection_name="test_col", dimension=4)
    store1.close()

    with pytest.raises(
        IndexIncompatibilityError, match="dimension 4, but current settings require 8"
    ):
        QdrantVectorStore(path=db_path, collection_name="test_col", dimension=8)


def test_qdrant_filter_isolation(tmp_path: Path):
    store = QdrantVectorStore(path=tmp_path / "qdrant_filter", dimension=4)

    c_dbms = make_dummy_chunk(
        "c_dbms", subject="Database Management Systems", unit=1, text="DBMS chunk"
    )
    c_os = make_dummy_chunk("c_os", subject="Operating Systems", unit=1, text="OS chunk")
    c_dbms_u2 = make_dummy_chunk(
        "c_dbms_u2", subject="Database Management Systems", unit=2, text="DBMS Unit 2"
    )
    c_pyq = make_dummy_chunk(
        "c_pyq", doc_type=DocumentType.PYQ, text="Question 1: Explain database normalization."
    )

    # Identical vector for all chunks
    vec = [0.5, 0.5, 0.5, 0.5]
    store.upsert([c_dbms, c_os, c_dbms_u2, c_pyq], [vec, vec, vec, vec])
    assert store.count() == 4

    # Filter by subject: Operating Systems only
    res_os = store.search(vec, top_k=5, filters=VectorFilter(subject="Operating Systems"))
    assert len(res_os) == 1
    assert res_os[0].chunk_id == "c_os"
    assert res_os[0].metadata.subject == "Operating Systems"

    # Filter by subject + unit: DBMS Unit 2 only
    res_dbms_u2 = store.search(
        vec, top_k=5, filters=VectorFilter(subject="Database Management Systems", unit=2)
    )
    assert len(res_dbms_u2) == 1
    assert res_dbms_u2[0].chunk_id == "c_dbms_u2"

    # Filter by unit that has no chunks
    res_empty = store.search(vec, top_k=5, filters=VectorFilter(unit=99))
    assert len(res_empty) == 0

    answer_sources = store.search(
        vec,
        top_k=5,
        filters=VectorFilter(exclude_doc_types=(DocumentType.PYQ,)),
    )
    assert {result.chunk_id for result in answer_sources} == {"c_dbms", "c_os", "c_dbms_u2"}

    store.close()


def test_qdrant_delete_and_get_chunks(tmp_path: Path):
    store = QdrantVectorStore(path=":memory:", dimension=2)
    c1 = make_dummy_chunk("chunk_1", text="T1")
    c2 = make_dummy_chunk("chunk_2", text="T2")

    store.upsert([c1, c2], [[1.0, 0.0], [0.0, 1.0]])
    assert store.count() == 2

    retrieved = store.get_chunks(["chunk_1"])
    assert len(retrieved) == 1
    assert retrieved[0].id == "chunk_1"
    assert retrieved[0].text == "T1"

    deleted = store.delete_chunks(["chunk_1"])
    assert deleted == 1
    assert store.count() == 1
    assert len(store.get_chunks(["chunk_1"])) == 0
    store.close()


def test_qdrant_scroll_chunks_and_filtering(tmp_path: Path):
    store = QdrantVectorStore(path=":memory:", dimension=2)
    c1 = make_dummy_chunk("c1", subject="Database Management Systems", unit=1, text="DBMS Unit 1")
    c2 = make_dummy_chunk("c2", subject="Database Management Systems", unit=2, text="DBMS Unit 2")
    c3 = make_dummy_chunk("c3", subject="Operating Systems", unit=1, text="OS Unit 1")

    store.upsert([c1, c2, c3], [[1.0, 0.0], [0.0, 1.0], [0.5, 0.5]])

    # Scroll all chunks
    all_chunks = store.scroll_chunks()
    assert len(all_chunks) == 3
    chunk_ids = {c.id for c in all_chunks}
    assert chunk_ids == {"c1", "c2", "c3"}

    # Scroll with subject filter
    dbms_chunks = store.scroll_chunks(filters=VectorFilter(subject="Database Management Systems"))
    assert len(dbms_chunks) == 2
    assert {c.id for c in dbms_chunks} == {"c1", "c2"}

    # Scroll with subject + unit filter
    u2_chunks = store.scroll_chunks(
        filters=VectorFilter(subject="Database Management Systems", unit=2)
    )
    assert len(u2_chunks) == 1
    assert u2_chunks[0].id == "c2"
    assert u2_chunks[0].text == "DBMS Unit 2"

    # Scroll with limit
    limited = store.scroll_chunks(limit=2)
    assert len(limited) == 2

    store.close()

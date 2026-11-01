"""Tests for IndexPipeline, ManifestStore, unchanged skipping, and changed document replacement."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from app.ingestion.models import DocumentTags
from app.retrieval.errors import IndexIncompatibilityError
from app.retrieval.fake import FakeEmbeddingClient
from app.retrieval.indexer import IndexPipeline, recover_pending_cleanup
from app.retrieval.manifest import ManifestStore
from app.retrieval.qdrant import QdrantVectorStore


def test_manifest_store_compatibility_check(tmp_path: Path):
    db_path = tmp_path / "manifest.sqlite3"
    store = ManifestStore(db_path)
    # First init records metadata
    store.validate_or_set_index_compatibility(
        provider="gemini", model="gemini-embedding-001", dimension=768
    )

    # Reopening with identical config passes
    store.validate_or_set_index_compatibility(
        provider="gemini", model="gemini-embedding-001", dimension=768
    )

    # Reopening with dimension mismatch raises
    with pytest.raises(
        IndexIncompatibilityError, match="dimension 768, but current configuration requires 384"
    ):
        store.validate_or_set_index_compatibility(
            provider="gemini", model="gemini-embedding-001", dimension=384
        )

    # Reopening with model mismatch raises
    with pytest.raises(IndexIncompatibilityError, match="cannot be mixed"):
        store.validate_or_set_index_compatibility(
            provider="bge", model="bge-small-en-v1.5", dimension=768
        )
    store.close()


def test_replacement_key_preserves_pyqs_from_different_years():
    tags_2024 = DocumentTags(subject="Database Management Systems", doc_type="pyq", year=2024)
    tags_2025 = DocumentTags(subject="Database Management Systems", doc_type="pyq", year=2025)

    key_2024 = ManifestStore.compute_replacement_key("pyq.pdf", tags_2024)
    key_2025 = ManifestStore.compute_replacement_key("pyq.pdf", tags_2025)

    assert key_2024 != key_2025


def test_index_pipeline_unchanged_document_skips_embedding_and_qdrant(
    tmp_path: Path, make_ingestion_result
):
    qdrant = QdrantVectorStore(path=tmp_path / "qdrant", dimension=16)
    manifest = ManifestStore(tmp_path / "manifest.sqlite3")
    fake_client = FakeEmbeddingClient(dimension=16)

    pipeline = IndexPipeline(
        vector_store=qdrant,
        manifest_store=manifest,
        embedding_client=fake_client,
    )

    doc_result = make_ingestion_result(["Chunk 1 text", "Chunk 2 text"])

    # 1. First index -> status is 'indexed'
    res1 = pipeline.index_document(doc_result)
    assert res1.status == "indexed"
    assert res1.chunks_indexed == 2
    assert qdrant.count() == 2
    assert fake_client.call_count == 1

    # 2. Second index with same result -> status is 'unchanged'
    res2 = pipeline.index_document(doc_result)
    assert res2.status == "unchanged"
    assert res2.chunks_indexed == 0
    # Embedding client should NOT have been called again!
    assert fake_client.call_count == 1
    assert qdrant.count() == 2

    # 3. Force re-index -> status is 'replaced' (or re-indexed)
    res3 = pipeline.index_document(doc_result, force=True)
    assert res3.status == "replaced"
    assert res3.chunks_indexed == 2
    assert fake_client.call_count == 2
    assert qdrant.count() == 2

    qdrant.close()
    manifest.close()


def test_index_pipeline_changed_document_replaces_obsolete_chunks(
    tmp_path: Path, make_ingestion_result
):
    qdrant = QdrantVectorStore(path=tmp_path / "qdrant", dimension=16)
    manifest = ManifestStore(tmp_path / "manifest.sqlite3")
    fake_client = FakeEmbeddingClient(dimension=16)

    pipeline = IndexPipeline(
        vector_store=qdrant,
        manifest_store=manifest,
        embedding_client=fake_client,
    )

    # Version 1 of notes.pdf has 3 chunks
    v1_result = make_ingestion_result(
        ["Unit 1: Introduction", "Unit 1: Architecture", "Unit 1: ER Modeling"],
        source_file="notes.pdf",
    )
    res_v1 = pipeline.index_document(v1_result)
    assert res_v1.status == "indexed"
    assert qdrant.count() == 3

    # Version 2 of notes.pdf (same logical document slot) is updated with 2 chunks
    v2_result = make_ingestion_result(
        ["Unit 1: Revised Introduction", "Unit 1: Architecture v2"],
        source_file="notes.pdf",
    )
    res_v2 = pipeline.index_document(v2_result)
    assert res_v2.status == "replaced"
    assert res_v2.chunks_indexed == 2
    assert res_v2.replaced_chunks == 3  # All 3 old chunks removed
    # Qdrant should now contain ONLY the 2 new chunks, no lingering obsolete chunks!
    assert qdrant.count() == 2

    # Manifest should record updated chunk count
    stored_manifest = manifest.get_manifest(res_v2.replacement_key)
    assert stored_manifest is not None
    assert stored_manifest.chunk_count == 2
    assert stored_manifest.document_id == v2_result.document_id

    qdrant.close()
    manifest.close()


def test_failed_old_chunk_cleanup_is_journaled_and_recoverable(
    tmp_path: Path, make_ingestion_result, monkeypatch
):
    qdrant = QdrantVectorStore(path=tmp_path / "qdrant", dimension=16)
    manifest = ManifestStore(tmp_path / "manifest.sqlite3")
    fake_client = FakeEmbeddingClient(dimension=16)
    pipeline = IndexPipeline(qdrant, manifest, fake_client)

    original = make_ingestion_result(["Old source passage"], source_file="notes.pdf")
    updated = make_ingestion_result(["Updated source passage"], source_file="notes.pdf")
    pipeline.index_document(original)

    def fail_delete(chunk_ids):
        raise RuntimeError("simulated Qdrant delete failure")

    monkeypatch.setattr(qdrant, "delete_chunks", fail_delete)
    with pytest.raises(RuntimeError, match="simulated Qdrant delete failure"):
        pipeline.index_document(updated)

    tags = pipeline._extract_document_tags(updated)
    pending = manifest.get_manifest(manifest.compute_replacement_key("notes.pdf", tags))
    assert pending is not None
    assert pending.status == "cleanup_pending"
    assert pending.pending_delete_ids == [chunk.id for chunk in original.chunks]
    assert qdrant.count() == 2

    monkeypatch.setattr(qdrant, "delete_chunks", QdrantVectorStore.delete_chunks.__get__(qdrant))
    recover_pending_cleanup(manifest, qdrant)
    recovered = manifest.get_manifest(pending.replacement_key)
    assert recovered is not None
    assert recovered.status == "indexed"
    assert recovered.pending_delete_ids == []
    assert qdrant.count() == 1

    qdrant.close()
    manifest.close()


def test_manifest_failure_rolls_back_new_qdrant_points(
    tmp_path: Path, make_ingestion_result, monkeypatch
):
    qdrant = QdrantVectorStore(path=tmp_path / "qdrant", dimension=16)
    manifest = ManifestStore(tmp_path / "manifest.sqlite3")
    fake_client = FakeEmbeddingClient(dimension=16)
    pipeline = IndexPipeline(qdrant, manifest, fake_client)
    result = make_ingestion_result(["Source passage"])

    def fail_record(**kwargs):
        raise RuntimeError("simulated SQLite manifest failure")

    monkeypatch.setattr(manifest, "record_manifest", fail_record)
    with pytest.raises(RuntimeError, match="simulated SQLite manifest failure"):
        pipeline.index_document(result)

    assert qdrant.count() == 0
    assert manifest.list_manifests() == []
    qdrant.close()
    manifest.close()


def test_indexing_failure_does_not_corrupt_manifest(tmp_path: Path, make_ingestion_result):
    qdrant = QdrantVectorStore(path=tmp_path / "qdrant", dimension=16)
    manifest = ManifestStore(tmp_path / "manifest.sqlite3")
    fake_client = FakeEmbeddingClient(dimension=16)

    pipeline = IndexPipeline(
        vector_store=qdrant,
        manifest_store=manifest,
        embedding_client=fake_client,
    )

    # 1. Successfully index an initial document
    doc_initial = make_ingestion_result(["Initial valid chunk"], source_file="doc_a.pdf")
    pipeline.index_document(doc_initial)
    assert qdrant.count() == 1
    assert manifest.count_chunks() == 1

    # 2. Simulate Qdrant upsert error on next document
    doc_fail = make_ingestion_result(["Another chunk"], source_file="doc_b.pdf")
    mock_qdrant = MagicMock(spec=qdrant)
    mock_qdrant.upsert.side_effect = RuntimeError("Disk full simulation")

    pipeline_fail = IndexPipeline(
        vector_store=mock_qdrant,
        manifest_store=manifest,
        embedding_client=fake_client,
    )

    with pytest.raises(RuntimeError, match="Disk full simulation"):
        pipeline_fail.index_document(doc_fail)

    # Verify that initial document in SQLite remains valid and untouched
    assert manifest.count_chunks() == 1
    manifest_a = manifest.get_manifest(
        manifest.compute_replacement_key(
            "doc_a.pdf",
            DocumentTags(
                subject="Database Management Systems", doc_type="notes", unit=1, year=2026
            ),
        )
    )
    assert manifest_a is not None
    assert manifest_a.status == "indexed"

    qdrant.close()
    manifest.close()

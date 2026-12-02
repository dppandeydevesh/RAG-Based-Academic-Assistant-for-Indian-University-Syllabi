"""Pipeline coordinating document manifests, embeddings, and Qdrant indexing."""

import logging
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.ingestion.models import DocumentTags, IngestionResult
from app.retrieval.base import EmbeddingClient, EmbeddingTask, VectorStore
from app.retrieval.manifest import DocumentManifest, ManifestStore

logger = logging.getLogger(__name__)


def recover_pending_cleanup(manifest_store: ManifestStore, vector_store: VectorStore) -> None:
    """Retry Qdrant deletions recorded after a replacement interrupted cleanup."""
    for manifest in manifest_store.list_manifests():
        if not manifest.pending_delete_ids:
            continue
        vector_store.delete_chunks(manifest.pending_delete_ids)
        manifest_store.complete_pending_deletes(manifest.replacement_key)


class IndexingResult(BaseModel):
    """Execution report returned by the indexing pipeline."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: Literal["indexed", "replaced", "unchanged"]
    source_file: str
    document_id: str
    replacement_key: str
    chunks_indexed: int
    chunks_total: int
    replaced_chunks: int = 0


class IndexPipeline:
    """Orchestrates document indexing, idempotent caching, and obsolete chunk replacement."""

    def __init__(
        self,
        vector_store: VectorStore,
        manifest_store: ManifestStore,
        embedding_client: EmbeddingClient,
    ) -> None:
        self.vector_store = vector_store
        self.manifest_store = manifest_store
        self.embedding_client = embedding_client

        # Ensure index configuration is compatible across SQLite and vector store
        self.manifest_store.validate_or_set_index_compatibility(
            provider=self.embedding_client.provider,
            model=self.embedding_client.model_name,
            dimension=self.embedding_client.dimension,
        )
        recover_pending_cleanup(self.manifest_store, self.vector_store)

    def _extract_document_tags(self, result: IngestionResult) -> DocumentTags:
        if not result.chunks:
            raise ValueError(f"Ingestion result {result.source_file} has no chunks to index.")
        if result.tags is not None:
            return result.tags
        first = result.chunks[0].metadata
        units = {c.metadata.unit for c in result.chunks}
        common_unit = units.pop() if len(units) == 1 else None
        return DocumentTags(
            subject=first.subject,
            doc_type=first.doc_type,
            unit=common_unit,
            year=first.year,
        )

    def index_document(
        self,
        result: IngestionResult,
        *,
        force: bool = False,
    ) -> IndexingResult:
        """Index an ingested document result idempotently with replacement of changed files."""
        if not result.chunks:
            raise ValueError(f"Cannot index document {result.source_file} with 0 chunks.")

        tags = self._extract_document_tags(result)
        replacement_key = self.manifest_store.compute_replacement_key(result.source_file, tags)
        existing: DocumentManifest | None = self.manifest_store.get_manifest(replacement_key)

        # 1. Unchanged check: identical document_id and content_sha256
        if (
            not force
            and existing is not None
            and existing.content_sha256 == result.content_sha256
            and existing.document_id == result.document_id
            and existing.status == "indexed"
        ):
            return IndexingResult(
                status="unchanged",
                source_file=result.source_file,
                document_id=result.document_id,
                replacement_key=replacement_key,
                chunks_indexed=0,
                chunks_total=len(result.chunks),
                replaced_chunks=0,
            )

        # 2. Changed or new document: generate embeddings
        texts = [chunk.text for chunk in result.chunks]
        vectors = self.embedding_client.embed_texts(texts, task=EmbeddingTask.DOCUMENT)

        # 3. Upsert points into vector store
        self.vector_store.upsert(result.chunks, vectors)

        # 4. Commit updated manifest to SQLite
        new_chunk_ids = [chunk.id for chunk in result.chunks]
        old_set = set(existing.chunk_ids) if existing is not None else set()
        prior_pending = set(existing.pending_delete_ids) if existing is not None else set()
        new_set = set(new_chunk_ids)
        obsolete_ids = list((old_set | prior_pending) - new_set)
        try:
            self.manifest_store.record_manifest(
                replacement_key=replacement_key,
                source_file=result.source_file,
                tags=tags,
                document_id=result.document_id,
                content_sha256=result.content_sha256,
                chunk_ids=new_chunk_ids,
                pending_delete_ids=obsolete_ids,
                provider=self.embedding_client.provider,
                model=self.embedding_client.model_name,
                dimension=self.embedding_client.dimension,
                status="cleanup_pending" if obsolete_ids else "indexed",
            )
        except Exception:
            # New points are idempotent; roll back only points that were not in the old version.
            try:
                self.vector_store.delete_chunks(list(new_set - old_set))
            except Exception:
                logger.exception("Failed to roll back new Qdrant points after manifest failure.")
            raise

        # Journal obsolete IDs before attempting deletion, so a failed delete is recoverable.
        replaced_count = self.vector_store.delete_chunks(obsolete_ids) if obsolete_ids else 0
        if obsolete_ids:
            self.manifest_store.complete_pending_deletes(replacement_key)

        status_label: Literal["indexed", "replaced"] = (
            "replaced" if existing is not None else "indexed"
        )
        return IndexingResult(
            status=status_label,
            source_file=result.source_file,
            document_id=result.document_id,
            replacement_key=replacement_key,
            chunks_indexed=len(result.chunks),
            chunks_total=len(result.chunks),
            replaced_chunks=replaced_count,
        )

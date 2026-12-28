"""Pipeline coordinating document manifests, embeddings, and Qdrant indexing."""

import logging
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.ingestion.models import DocumentTags, IngestionResult
from app.retrieval.base import EmbeddingClient, EmbeddingTask, VectorStore
from app.retrieval.manifest import DocumentManifest, DurableManifestSource, ManifestStore

logger = logging.getLogger(__name__)


def _sync_manifests(manifest_store: ManifestStore, vector_store: VectorStore) -> None:
    """Make local document records match the durable ones, which outlive a restart."""
    if not isinstance(vector_store, DurableManifestSource):
        return
    durable = vector_store.manifests()
    local = {manifest.replacement_key: manifest for manifest in manifest_store.list_manifests()}
    for key, manifest in durable.items():
        if local.get(key) != manifest:
            manifest_store.put_manifest(manifest)
    for key in local.keys() - durable.keys():
        manifest_store.delete_manifest(key)


def _complete_cleanup(
    manifest_store: ManifestStore, vector_store: VectorStore, manifest: DocumentManifest
) -> None:
    """Record that a document's obsolete chunks are gone."""
    if isinstance(vector_store, DurableManifestSource):
        vector_store.save_manifest(
            manifest.model_copy(update={"pending_delete_ids": [], "status": "indexed"})
        )
    manifest_store.complete_pending_deletes(manifest.replacement_key)


def recover_pending_cleanup(manifest_store: ManifestStore, vector_store: VectorStore) -> bool:
    """Retry deletions left by an interrupted replacement; return whether any were made."""
    _sync_manifests(manifest_store, vector_store)
    recovered = False
    for manifest in manifest_store.list_manifests():
        if not manifest.pending_delete_ids:
            continue
        vector_store.delete_chunks(manifest.pending_delete_ids)
        _complete_cleanup(manifest_store, vector_store, manifest)
        recovered = True
    return recovered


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

    def _find_untracked_version(
        self, result: IngestionResult, tags: DocumentTags
    ) -> DocumentManifest | None:
        """Find an older version stored before file versions were recorded in Atlas.

        Those records were rebuilt from chunks, so they hold the unit seen in the
        text and not the uploader's tag. Match them by the same measure.
        """
        units = {chunk.metadata.unit for chunk in result.chunks}
        seen_unit = units.pop() if len(units) == 1 else None
        key = self.manifest_store.compute_replacement_key(
            result.source_file, tags.model_copy(update={"unit": seen_unit})
        )
        candidate = self.manifest_store.get_manifest(key)
        return candidate if candidate is not None and not candidate.content_sha256 else None

    def _has_all_chunks(self, chunk_ids: list[str]) -> bool:
        return len(self.vector_store.get_chunks(chunk_ids)) == len(set(chunk_ids))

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
        recorded: DocumentManifest | None = self.manifest_store.get_manifest(replacement_key)
        existing = recorded or self._find_untracked_version(result, tags)
        supersedes = existing.replacement_key if existing is not None and not recorded else None

        # 1. Unchanged check: identical content, and the store really holds it
        if (
            not force
            and existing is not None
            and existing.content_sha256 == result.content_sha256
            and existing.document_id == result.document_id
            and existing.status == "indexed"
            and self._has_all_chunks(existing.chunk_ids)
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

        # 4. Commit the updated manifest to SQLite, then to the durable store if there is one
        new_chunk_ids = [chunk.id for chunk in result.chunks]
        old_set = set(existing.chunk_ids) if existing is not None else set()
        prior_pending = set(existing.pending_delete_ids) if existing is not None else set()
        new_set = set(new_chunk_ids)
        obsolete_ids = list((old_set | prior_pending) - new_set)
        try:
            manifest = self.manifest_store.record_manifest(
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
            if isinstance(self.vector_store, DurableManifestSource):
                try:
                    self.vector_store.save_manifest(manifest, supersedes=supersedes)
                except Exception:
                    # Restore the local record first: its pending list names live chunks.
                    if recorded is not None:
                        self.manifest_store.put_manifest(recorded)
                    else:
                        self.manifest_store.delete_manifest(replacement_key)
                    raise
            if supersedes is not None:
                self.manifest_store.delete_manifest(supersedes)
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
            _complete_cleanup(self.manifest_store, self.vector_store, manifest)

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

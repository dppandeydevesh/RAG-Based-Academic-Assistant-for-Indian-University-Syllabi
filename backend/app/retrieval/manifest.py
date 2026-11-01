"""SQLite document manifests for tracking indexed documents, chunks, and index metadata."""

import hashlib
import json
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.ingestion.models import DocumentTags, DocumentType
from app.retrieval.errors import IndexIncompatibilityError


class DocumentManifest(BaseModel):
    """Metadata for an indexed document tracked in SQLite."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    replacement_key: str
    source_file: str
    subject: str
    doc_type: DocumentType
    unit: int | None = Field(default=None, ge=1, le=99)
    year: int | None = Field(default=None, ge=1900, le=2200)
    document_id: str
    content_sha256: str
    chunk_ids: list[str]
    pending_delete_ids: list[str] = Field(default_factory=list)
    chunk_count: int = Field(ge=0)
    indexed_at: str
    embedding_provider: str
    embedding_model: str
    embedding_dimension: int = Field(ge=1)
    status: str = "indexed"


class ManifestStore:
    """Manages SQLite storage of index metadata and document manifests."""

    SCHEMA_VERSION = "1"

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn: sqlite3.Connection | None = None
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            # The API creates request-scoped stores in sync dependencies and may
            # use them later from an async route's worker context. Each store is
            # confined to one request, so operations on this connection remain
            # sequential while allowing its cleanup to run in another thread.
            self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON;")
            self._conn.execute("PRAGMA journal_mode = WAL;")
        return self._conn

    def _init_db(self) -> None:
        conn = self._get_conn()
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS index_metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS document_manifests (
                    replacement_key TEXT PRIMARY KEY,
                    source_file TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    doc_type TEXT NOT NULL,
                    unit INTEGER,
                    year INTEGER,
                    document_id TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    chunk_ids TEXT NOT NULL,
                    pending_delete_ids TEXT NOT NULL DEFAULT '[]',
                    chunk_count INTEGER NOT NULL,
                    indexed_at TEXT NOT NULL,
                    embedding_provider TEXT NOT NULL,
                    embedding_model TEXT NOT NULL,
                    embedding_dimension INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'indexed'
                );
                """
            )
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(document_manifests)")}
            if "pending_delete_ids" not in columns:
                conn.execute(
                    "ALTER TABLE document_manifests ADD COLUMN "
                    "pending_delete_ids TEXT NOT NULL DEFAULT '[]'"
                )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_manifest_doc_id
                ON document_manifests(document_id);
                """
            )

    def validate_or_set_index_compatibility(
        self,
        provider: str,
        model: str,
        dimension: int,
    ) -> None:
        """Verify that existing index configuration matches current settings, or store them."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT key, value FROM index_metadata")
        stored = dict(cursor.fetchall())

        if not stored:
            with conn:
                conn.execute(
                    "INSERT INTO index_metadata (key, value) VALUES (?, ?)",
                    ("schema_version", self.SCHEMA_VERSION),
                )
                conn.execute(
                    "INSERT INTO index_metadata (key, value) VALUES (?, ?)",
                    ("embedding_provider", provider),
                )
                conn.execute(
                    "INSERT INTO index_metadata (key, value) VALUES (?, ?)",
                    ("embedding_model", model),
                )
                conn.execute(
                    "INSERT INTO index_metadata (key, value) VALUES (?, ?)",
                    ("embedding_dimension", str(dimension)),
                )
            return

        stored_dim = int(stored.get("embedding_dimension", -1))
        stored_model = stored.get("embedding_model")
        stored_provider = stored.get("embedding_provider")

        if stored_dim != dimension:
            raise IndexIncompatibilityError(
                f"Existing index in '{self.db_path}' uses dimension {stored_dim}, "
                f"but current configuration requires {dimension}. "
                "Re-indexing into a clean path or matching configuration is required."
            )
        if stored_model != model or stored_provider != provider:
            raise IndexIncompatibilityError(
                f"Existing index in '{self.db_path}' was created with "
                f"{stored_provider}:{stored_model}, but current configuration is "
                f"{provider}:{model}. Vectors from different models cannot be mixed."
            )

    @staticmethod
    def compute_replacement_key(source_file: str, tags: DocumentTags) -> str:
        """Derive a stable replacement key based on logical source document identity."""
        canonical = json.dumps(
            {
                "doc_type": tags.doc_type.value,
                "source_file": source_file,
                "subject": tags.subject,
                "unit": tags.unit,
                "year": tags.year,
            },
            sort_keys=True,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def get_manifest(self, replacement_key: str) -> DocumentManifest | None:
        """Find a document manifest by its replacement key."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT * FROM document_manifests WHERE replacement_key = ?
            """,
            (replacement_key,),
        )
        row = cursor.fetchone()
        if not row:
            return None
        return DocumentManifest(
            replacement_key=row["replacement_key"],
            source_file=row["source_file"],
            subject=row["subject"],
            doc_type=DocumentType(row["doc_type"]),
            unit=row["unit"],
            year=row["year"],
            document_id=row["document_id"],
            content_sha256=row["content_sha256"],
            chunk_ids=json.loads(row["chunk_ids"]),
            pending_delete_ids=json.loads(row["pending_delete_ids"]),
            chunk_count=row["chunk_count"],
            indexed_at=row["indexed_at"],
            embedding_provider=row["embedding_provider"],
            embedding_model=row["embedding_model"],
            embedding_dimension=row["embedding_dimension"],
            status=row["status"],
        )

    def record_manifest(
        self,
        replacement_key: str,
        source_file: str,
        tags: DocumentTags,
        document_id: str,
        content_sha256: str,
        chunk_ids: Sequence[str],
        provider: str,
        model: str,
        dimension: int,
        status: str = "indexed",
        pending_delete_ids: Sequence[str] = (),
    ) -> DocumentManifest:
        """Insert or replace a document manifest entry in SQLite."""
        now = datetime.now(UTC).isoformat()
        chunk_ids_list = list(chunk_ids)
        manifest = DocumentManifest(
            replacement_key=replacement_key,
            source_file=source_file,
            subject=tags.subject,
            doc_type=tags.doc_type,
            unit=tags.unit,
            year=tags.year,
            document_id=document_id,
            content_sha256=content_sha256,
            chunk_ids=chunk_ids_list,
            pending_delete_ids=list(pending_delete_ids),
            chunk_count=len(chunk_ids_list),
            indexed_at=now,
            embedding_provider=provider,
            embedding_model=model,
            embedding_dimension=dimension,
            status=status,
        )

        conn = self._get_conn()
        with conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO document_manifests (
                    replacement_key, source_file, subject, doc_type, unit, year,
                    document_id, content_sha256, chunk_ids, pending_delete_ids, chunk_count,
                    indexed_at, embedding_provider, embedding_model,
                    embedding_dimension, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    manifest.replacement_key,
                    manifest.source_file,
                    manifest.subject,
                    manifest.doc_type.value,
                    manifest.unit,
                    manifest.year,
                    manifest.document_id,
                    manifest.content_sha256,
                    json.dumps(manifest.chunk_ids),
                    json.dumps(manifest.pending_delete_ids),
                    manifest.chunk_count,
                    manifest.indexed_at,
                    manifest.embedding_provider,
                    manifest.embedding_model,
                    manifest.embedding_dimension,
                    manifest.status,
                ),
            )
        return manifest

    def complete_pending_deletes(self, replacement_key: str) -> None:
        """Mark a replacement complete after Qdrant removed its obsolete chunks."""
        conn = self._get_conn()
        with conn:
            conn.execute(
                """UPDATE document_manifests
                   SET pending_delete_ids = '[]', status = 'indexed'
                   WHERE replacement_key = ?""",
                (replacement_key,),
            )

    def delete_manifest(self, replacement_key: str) -> bool:
        """Remove a manifest entry by replacement key."""
        conn = self._get_conn()
        with conn:
            cursor = conn.execute(
                "DELETE FROM document_manifests WHERE replacement_key = ?",
                (replacement_key,),
            )
            return cursor.rowcount > 0

    def list_manifests(self) -> list[DocumentManifest]:
        """List all indexed document manifests."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM document_manifests ORDER BY indexed_at DESC")
        manifests: list[DocumentManifest] = []
        for row in cursor.fetchall():
            manifests.append(
                DocumentManifest(
                    replacement_key=row["replacement_key"],
                    source_file=row["source_file"],
                    subject=row["subject"],
                    doc_type=DocumentType(row["doc_type"]),
                    unit=row["unit"],
                    year=row["year"],
                    document_id=row["document_id"],
                    content_sha256=row["content_sha256"],
                    chunk_ids=json.loads(row["chunk_ids"]),
                    pending_delete_ids=json.loads(row["pending_delete_ids"]),
                    chunk_count=row["chunk_count"],
                    indexed_at=row["indexed_at"],
                    embedding_provider=row["embedding_provider"],
                    embedding_model=row["embedding_model"],
                    embedding_dimension=row["embedding_dimension"],
                    status=row["status"],
                )
            )
        return manifests

    def count_chunks(self) -> int:
        """Return the total number of chunks across all indexed documents."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT COALESCE(SUM(chunk_count), 0) FROM document_manifests WHERE status = 'indexed'"
        )
        row = cursor.fetchone()
        return int(row[0]) if row else 0

    def close(self) -> None:
        """Close SQLite database connection."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None

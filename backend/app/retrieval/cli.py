"""Local retrieval and indexing CLI; HTTP access waits for faculty authentication."""

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError
from pydantic_settings import SettingsError

from app.config import Settings
from app.ingestion.models import DocumentType, IngestionResult
from app.retrieval.base import VectorFilter
from app.retrieval.cache import CachedEmbeddingClient
from app.retrieval.errors import RetrievalError
from app.retrieval.factory import (
    create_embedding_client,
    create_manifest_store,
    create_vector_store,
)
from app.retrieval.indexer import IndexPipeline, recover_pending_cleanup


def _handle_index(args: argparse.Namespace, settings: Settings) -> int:
    source_path = Path(args.source)
    if not source_path.is_file():
        raise RetrievalError(f"Ingestion result file not found: {source_path}")

    try:
        data = json.loads(source_path.read_text(encoding="utf-8"))
        result = IngestionResult.model_validate(data)
    except Exception as exc:
        raise RetrievalError(f"Failed to parse ingestion result from {source_path}: {exc}") from exc

    embedding_client = create_embedding_client(settings, use_cache=not args.no_cache)
    vector_store = create_vector_store(settings)
    manifest_store = create_manifest_store(settings)

    try:
        pipeline = IndexPipeline(vector_store, manifest_store, embedding_client)
        index_result = pipeline.index_document(result, force=args.force)

        hits, misses = 0, 0
        if isinstance(embedding_client, CachedEmbeddingClient):
            hits, misses = embedding_client.hits, embedding_client.misses

        summary = {
            "status": index_result.status,
            "source_file": index_result.source_file,
            "document_id": index_result.document_id,
            "replacement_key": index_result.replacement_key,
            "chunks_indexed": index_result.chunks_indexed,
            "chunks_total": index_result.chunks_total,
            "replaced_chunks": index_result.replaced_chunks,
            "cache_hits": hits,
            "cache_misses": misses,
        }
        print(json.dumps(summary, indent=2))
        return 0
    finally:
        embedding_client.close()
        vector_store.close()
        manifest_store.close()


def _handle_search(args: argparse.Namespace, settings: Settings) -> int:
    embedding_client = create_embedding_client(settings)
    vector_store = create_vector_store(settings)
    manifest_store = create_manifest_store(settings)

    try:
        manifest_store.validate_or_set_index_compatibility(
            provider=embedding_client.provider,
            model=embedding_client.model_name,
            dimension=embedding_client.dimension,
        )
        recover_pending_cleanup(manifest_store, vector_store)
        query_vector = embedding_client.embed_query(args.query)

        filters = None
        if any(
            x is not None
            for x in (args.subject, args.doc_type, args.unit, args.year, args.source_file)
        ):
            doc_type_val = DocumentType(args.doc_type) if args.doc_type else None
            filters = VectorFilter(
                subject=args.subject,
                doc_type=doc_type_val,
                unit=args.unit,
                year=args.year,
                source_file=args.source_file,
            )

        matches = vector_store.search(
            query_vector,
            top_k=args.top_k or settings.retrieval_top_k,
            filters=filters,
        )

        formatted_matches = [
            {
                "chunk_id": m.chunk_id,
                "score": round(m.score, 4),
                "source_file": m.metadata.source_file,
                "subject": m.metadata.subject,
                "doc_type": m.metadata.doc_type.value,
                "unit": m.metadata.unit,
                "page": m.metadata.page,
                "page_kind": m.metadata.page_kind,
                "extraction": m.metadata.extraction,
                "snippet": m.text[:250] + ("..." if len(m.text) > 250 else ""),
            }
            for m in matches
        ]

        print(
            json.dumps(
                {
                    "query": args.query,
                    "total_matches": len(matches),
                    "matches": formatted_matches,
                },
                indent=2,
            )
        )
        return 0
    finally:
        embedding_client.close()
        vector_store.close()
        manifest_store.close()


def _handle_status(args: argparse.Namespace, settings: Settings) -> int:
    embedding_client = create_embedding_client(settings, use_cache=False)
    vector_store = create_vector_store(settings)
    manifest_store = create_manifest_store(settings)

    try:
        manifest_store.validate_or_set_index_compatibility(
            provider=embedding_client.provider,
            model=embedding_client.model_name,
            dimension=embedding_client.dimension,
        )
        recover_pending_cleanup(manifest_store, vector_store)
        manifests = manifest_store.list_manifests()
        qdrant_count = vector_store.count()
        sqlite_chunk_count = manifest_store.count_chunks()

        info = {
            "embedding_provider": settings.embedding_provider,
            "qdrant_path": str(settings.qdrant_path),
            "sqlite_path": str(settings.sqlite_path),
            "documents_indexed": len(manifests),
            "sqlite_chunk_count": sqlite_chunk_count,
            "qdrant_point_count": qdrant_count,
            "manifests": [
                {
                    "source_file": m.source_file,
                    "subject": m.subject,
                    "unit": m.unit,
                    "doc_type": m.doc_type.value,
                    "chunks": m.chunk_count,
                    "indexed_at": m.indexed_at,
                }
                for m in manifests
            ],
        }
        print(json.dumps(info, indent=2))
        return 0
    finally:
        embedding_client.close()
        vector_store.close()
        manifest_store.close()


def main(argv: list[str] | None = None) -> int:
    """Index an ingested JSON or run a test search against stored vectors."""
    parser = argparse.ArgumentParser(
        description="Local vector indexing and dense search for academic materials."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Subcommand: index
    index_parser = subparsers.add_parser("index", help="Index an ingested JSON document.")
    index_parser.add_argument("source", type=Path, help="Path to IngestionResult JSON file.")
    index_parser.add_argument(
        "--force", action="store_true", help="Re-index even if content is unchanged."
    )
    index_parser.add_argument(
        "--no-cache", action="store_true", help="Bypass disk embedding cache."
    )

    # Subcommand: search
    search_parser = subparsers.add_parser("search", help="Dense vector search test.")
    search_parser.add_argument("query", type=str, help="Search query string.")
    search_parser.add_argument("--subject", type=str)
    search_parser.add_argument("--doc-type", choices=[item.value for item in DocumentType])
    search_parser.add_argument("--unit", type=int)
    search_parser.add_argument("--year", type=int)
    search_parser.add_argument("--source-file", type=str)
    search_parser.add_argument("--top-k", type=int, default=5)

    # Subcommand: status
    subparsers.add_parser("status", help="Display index and collection statistics.")

    args = parser.parse_args(argv)

    try:
        settings = Settings()
        if args.command == "index":
            return _handle_index(args, settings)
        elif args.command == "search":
            return _handle_search(args, settings)
        elif args.command == "status":
            return _handle_status(args, settings)
        else:
            parser.print_help(sys.stderr)
            return 2
    except (RetrievalError, ValidationError, SettingsError, OSError) as exc:
        print(f"Indexing command failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

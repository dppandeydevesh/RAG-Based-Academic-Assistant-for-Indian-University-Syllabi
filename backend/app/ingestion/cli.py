"""Local ingestion command; HTTP ingestion waits for faculty authentication."""

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError
from pydantic_settings import SettingsError

from app.config import Settings, normalize_subject
from app.ingestion.errors import IngestionError
from app.ingestion.models import DocumentTags, DocumentType
from app.ingestion.pipeline import ingest_document, write_result


def main(argv: list[str] | None = None) -> int:
    """Write an ingestion result, print a concise summary, and return an exit code."""
    parser = argparse.ArgumentParser(description="Extract and chunk a local PDF or DOCX.")
    parser.add_argument("source", type=Path)
    parser.add_argument("--subject", required=True)
    parser.add_argument("--doc-type", required=True, choices=[item.value for item in DocumentType])
    parser.add_argument("--unit", type=int, help="Assert that the entire file belongs to this unit")
    parser.add_argument("--year", type=int)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument(
        "--force", action="store_true", help="Reprocess even if a cache entry exists"
    )
    args = parser.parse_args(argv)
    try:
        if args.source.resolve() == args.output.resolve():
            raise IngestionError("Output must not overwrite the source file.")
        if args.output.suffix.lower() != ".json":
            raise IngestionError("Output must use the .json extension.")
        if args.output.exists() and args.source.exists() and args.output.samefile(args.source):
            raise IngestionError("Output must not overwrite the source file.")
        settings = Settings()
        normalized_subject = normalize_subject(args.subject, settings.subjects) or args.subject
        tags = DocumentTags(
            subject=normalized_subject,
            doc_type=args.doc_type,
            unit=args.unit,
            year=args.year,
        )
        result = ingest_document(
            args.source,
            tags,
            settings,
            use_cache=not args.no_cache,
            force=args.force,
        )
        write_result(result, args.output)
    except (IngestionError, ValidationError, SettingsError, OSError) as exc:
        print(f"Ingestion failed: {exc}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "source_file": result.source_file,
                "pages": len(result.pages),
                "chunks": len(result.chunks),
                "cache_hit": result.cache_hit,
                "warnings": result.warnings,
                "output": str(args.output),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

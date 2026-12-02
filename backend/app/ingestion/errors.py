"""User-facing ingestion failures, without provider or parser tracebacks."""


class IngestionError(ValueError):
    """A document cannot be safely or meaningfully ingested."""

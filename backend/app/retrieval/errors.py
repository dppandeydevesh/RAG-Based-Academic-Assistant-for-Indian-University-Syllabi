"""Actionable error types for embeddings, vector storage, and indexing."""


class RetrievalError(Exception):
    """Base error for all retrieval and indexing operations."""


class EmbeddingProviderError(RetrievalError):
    """Base error for embedding provider API and model failures."""


class MissingApiKeyError(EmbeddingProviderError):
    """Raised when an embedding provider requires an API key that is not set."""


class RateLimitError(EmbeddingProviderError):
    """Raised when provider rate limits are exceeded after retries."""


class EmbeddingTimeoutError(EmbeddingProviderError):
    """Raised when embedding provider requests time out after retries."""


class IndexIncompatibilityError(RetrievalError):
    """Raised when reopening an index whose model or dimensions conflict with configuration."""


class DocumentNotFoundError(RetrievalError):
    """Raised when requested document is not found in manifests."""

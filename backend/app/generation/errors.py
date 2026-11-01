"""Actionable exception hierarchy for the generation subsystem."""


class GenerationError(Exception):
    """Base exception for all generation and LLM client errors."""


class MissingApiKeyError(GenerationError):
    """Raised when an API key is required but not configured."""


class RateLimitError(GenerationError):
    """Raised when the generation provider returns HTTP 429 rate limit exceeded."""


class GenerationTimeoutError(GenerationError):
    """Raised when upstream generation network requests time out."""


class GenerationProviderError(GenerationError):
    """Raised when the generation provider returns an unhandled HTTP error."""


class MalformedGenerationError(GenerationError):
    """Raised when the generation output cannot be parsed into the expected JSON structure."""

"""Exceptions for authentication and role validation."""


class AuthError(Exception):
    """Base exception for authentication and authorization errors."""


class InvalidCredentialsError(AuthError):
    """Raised when username does not exist or password does not match."""


class UserAlreadyExistsError(AuthError):
    """Raised when attempting to create a user with an existing username."""


class InvalidRoleError(AuthError):
    """Raised when an unapproved role is specified."""


class MissingJwtSecretError(AuthError):
    """Raised when JWT operations are attempted without a configured secret."""


class InvalidTokenError(AuthError):
    """Raised when a JWT is malformed, has an invalid signature, or invalid claims."""


class ExpiredTokenError(InvalidTokenError):
    """Raised when a JWT has expired."""


class InsufficientRoleError(AuthError):
    """Raised when an authenticated user lacks the required role for an operation."""

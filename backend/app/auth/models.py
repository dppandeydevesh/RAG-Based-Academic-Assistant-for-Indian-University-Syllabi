"""Data models and schemas for authentication and authorization."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class UserRole(StrEnum):
    """Permitted application user roles."""

    STUDENT = "student"
    ADMIN = "admin"


class StoredUser(BaseModel):
    """User record stored in the local SQLite database."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    username: str
    password_hash: str
    role: UserRole
    created_at: str
    disabled: bool = False
    token_version: int = 0


class AuthenticatedUser(BaseModel):
    """Authenticated user context propagated through request dependencies."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    username: str
    role: UserRole
    token_version: int = 0


class TokenPayload(BaseModel):
    """Decoded JWT payload claims."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    sub: str
    role: UserRole
    exp: int
    iat: int
    ver: int = 0


class LoginRequest(BaseModel):
    """Payload for user authentication / login."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(..., min_length=1, max_length=100, description="Unique username.")
    password: str = Field(..., min_length=1, max_length=200, description="User plaintext password.")


class TokenResponse(BaseModel):
    """Bearer access token response returned upon successful authentication."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    access_token: str
    token_type: str = "bearer"
    role: UserRole
    expires_in: int

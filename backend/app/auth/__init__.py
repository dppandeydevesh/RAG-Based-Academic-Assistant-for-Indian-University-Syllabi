"""Authentication and authorization package for local accounts and role-gated APIs."""

from app.auth.deps import (
    get_current_user,
    get_user_store,
    require_admin,
    require_roles,
    require_student_or_admin,
)
from app.auth.errors import (
    AuthError,
    ExpiredTokenError,
    InsufficientRoleError,
    InvalidCredentialsError,
    InvalidRoleError,
    InvalidTokenError,
    MissingJwtSecretError,
    UserAlreadyExistsError,
)
from app.auth.hasher import hash_password, verify_password
from app.auth.jwt import create_access_token, decode_access_token
from app.auth.models import (
    AuthenticatedUser,
    LoginRequest,
    StoredUser,
    TokenPayload,
    TokenResponse,
    UserRole,
)
from app.auth.store import UserStore

__all__ = [
    "AuthError",
    "AuthenticatedUser",
    "ExpiredTokenError",
    "InsufficientRoleError",
    "InvalidCredentialsError",
    "InvalidRoleError",
    "InvalidTokenError",
    "LoginRequest",
    "MissingJwtSecretError",
    "StoredUser",
    "TokenPayload",
    "TokenResponse",
    "UserAlreadyExistsError",
    "UserRole",
    "UserStore",
    "create_access_token",
    "decode_access_token",
    "get_current_user",
    "get_user_store",
    "hash_password",
    "require_admin",
    "require_roles",
    "require_student_or_admin",
    "verify_password",
]

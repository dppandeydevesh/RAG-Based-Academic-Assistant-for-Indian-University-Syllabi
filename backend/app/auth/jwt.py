"""JWT token issuance and verification."""

import warnings
from datetime import UTC, datetime, timedelta

import jwt

from app.auth.errors import (
    ExpiredTokenError,
    InvalidTokenError,
    MissingJwtSecretError,
)
from app.auth.models import TokenPayload, UserRole


def create_access_token(
    username: str,
    role: UserRole,
    secret_key: str | None,
    expires_delta: timedelta,
    algorithm: str = "HS256",
) -> str:
    """Create a signed, expiring JWT access token.

    Raises:
        MissingJwtSecretError: If secret_key is None or whitespace.
    """
    if not secret_key or not secret_key.strip():
        raise MissingJwtSecretError("JWT secret key is not configured on the server.")

    now = datetime.now(UTC)
    expire = now + expires_delta
    payload = {
        "sub": username,
        "role": role.value,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=jwt.InsecureKeyLengthWarning)
        return jwt.encode(payload, secret_key, algorithm=algorithm)


def decode_access_token(
    token: str,
    secret_key: str | None,
    algorithm: str = "HS256",
) -> TokenPayload:
    """Decode and validate a signed JWT access token.

    Validates signature, expiration, subject, and role claims.

    Raises:
        MissingJwtSecretError: If secret_key is None or whitespace.
        ExpiredTokenError: If token has expired.
        InvalidTokenError: If token is malformed, has invalid signature, or invalid claims.
    """
    if not secret_key or not secret_key.strip():
        raise MissingJwtSecretError("JWT secret key is not configured on the server.")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", category=jwt.InsecureKeyLengthWarning)
            payload = jwt.decode(token, secret_key, algorithms=[algorithm])
    except jwt.ExpiredSignatureError as exc:
        raise ExpiredTokenError("Authentication token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise InvalidTokenError("Invalid authentication token.") from exc

    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise InvalidTokenError("Token missing valid 'sub' claim.")

    raw_role = payload.get("role")
    if not isinstance(raw_role, str):
        raise InvalidTokenError("Token missing valid 'role' claim.")

    try:
        role = UserRole(raw_role)
    except ValueError as exc:
        raise InvalidTokenError(f"Token contains unsupported role '{raw_role}'.") from exc

    exp = payload.get("exp")
    iat = payload.get("iat", 0)
    if not isinstance(exp, int):
        raise InvalidTokenError("Token missing valid 'exp' claim.")

    return TokenPayload(
        sub=sub,
        role=role,
        exp=exp,
        iat=int(iat) if isinstance(iat, (int, float)) else 0,
    )

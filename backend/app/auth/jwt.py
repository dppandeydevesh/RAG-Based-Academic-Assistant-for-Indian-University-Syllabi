"""JWT token issuance and verification."""

from datetime import UTC, datetime, timedelta

import jwt

from app.auth.errors import ExpiredTokenError, InvalidTokenError, MissingJwtSecretError
from app.auth.models import TokenPayload, UserRole

_ALLOWED_ALGORITHMS = frozenset({"HS256", "HS384", "HS512"})


def _validate_algorithm(algorithm: str) -> str:
    normalized = algorithm.strip().upper()
    if normalized not in _ALLOWED_ALGORITHMS:
        raise InvalidTokenError(f"Unsupported JWT algorithm '{algorithm}'.")
    return normalized


def create_access_token(
    username: str,
    role: UserRole,
    secret_key: str | None,
    expires_delta: timedelta,
    algorithm: str = "HS256",
    token_version: int = 0,
) -> str:
    """Create a signed, expiring JWT access token.

    Raises:
        MissingJwtSecretError: If secret_key is None or whitespace.
    """
    if not secret_key or not secret_key.strip():
        raise MissingJwtSecretError("JWT secret key is not configured on the server.")
    alg = _validate_algorithm(algorithm)

    now = datetime.now(UTC)
    expire = now + expires_delta
    payload = {
        "sub": username,
        "role": role.value,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "ver": int(token_version),
    }
    return jwt.encode(payload, secret_key, algorithm=alg)


def decode_access_token(
    token: str,
    secret_key: str | None,
    algorithm: str = "HS256",
) -> TokenPayload:
    """Decode and validate a signed JWT access token.

    Validates signature, expiration, subject, role, and token version claims.

    Raises:
        MissingJwtSecretError: If secret_key is None or whitespace.
        ExpiredTokenError: If token has expired.
        InvalidTokenError: If token is malformed, has invalid signature, or invalid claims.
    """
    if not secret_key or not secret_key.strip():
        raise MissingJwtSecretError("JWT secret key is not configured on the server.")
    alg = _validate_algorithm(algorithm)

    try:
        payload = jwt.decode(token, secret_key, algorithms=[alg])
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
    if isinstance(exp, bool) or not isinstance(exp, int):
        raise InvalidTokenError("Token missing valid 'exp' claim.")
    if isinstance(iat, bool) or not isinstance(iat, (int, float)):
        raise InvalidTokenError("Token has invalid 'iat' claim.")

    ver = payload.get("ver", 0)
    if isinstance(ver, bool) or not isinstance(ver, int) or ver < 0:
        raise InvalidTokenError("Token has invalid 'ver' claim.")

    return TokenPayload(
        sub=sub,
        role=role,
        exp=exp,
        iat=int(iat),
        ver=ver,
    )

"""FastAPI dependencies for user authentication and role verification."""

from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth.errors import ExpiredTokenError, InvalidTokenError, MissingJwtSecretError
from app.auth.jwt import decode_access_token
from app.auth.models import AuthenticatedUser, UserRole
from app.auth.store import UserStore
from app.config import Settings, get_settings

# HTTPBearer extracts Authorization: Bearer <token>
# auto_error=False allows us to return explicit custom 401 response details
_http_bearer = HTTPBearer(auto_error=False)


def get_user_store(
    settings: Annotated[Settings, Depends(get_settings)],
) -> Iterator[UserStore]:
    """Provide a request-scoped UserStore and always close its SQLite connection."""
    store = UserStore(settings.sqlite_path)
    try:
        yield store
    finally:
        store.close()


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_http_bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
    store: Annotated[UserStore, Depends(get_user_store)],
) -> AuthenticatedUser:
    """Validate Bearer JWT and return the authenticated user context.

    Raises:
        HTTPException 401: If credentials are missing, expired, or invalid.
        HTTPException 500: If JWT secret is not configured on the server.
    """
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_access_token(
            token=credentials.credentials,
            secret_key=settings.jwt_secret,
            algorithm=settings.jwt_algorithm,
        )
    except MissingJwtSecretError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                "JWT secret is not configured on the server. Set JWT_SECRET in environment or .env."
            ),
        ) from exc
    except ExpiredTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    # Verify user exists in the SQLite store, is active, and token claims match
    user = store.get_user(payload.sub)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account no longer exists.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if user.disabled:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is disabled.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if user.role != payload.role:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User role claim does not match stored user role.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if user.token_version != payload.ver:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has been revoked.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return AuthenticatedUser(
        username=user.username,
        role=user.role,
        token_version=user.token_version,
    )


def require_roles(*allowed_roles: UserRole) -> Callable[[AuthenticatedUser], AuthenticatedUser]:
    """Factory creating a dependency that enforces the current user has one of allowed_roles."""

    def role_checker(
        current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    ) -> AuthenticatedUser:
        if current_user.role not in allowed_roles:
            role_names = ", ".join(r.value for r in allowed_roles)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Insufficient permissions for role '{current_user.role.value}'. "
                    f"Requires one of: {role_names}."
                ),
            )
        return current_user

    return role_checker


# Ready-to-use role dependencies
require_student_or_admin = require_roles(UserRole.STUDENT, UserRole.ADMIN)
require_admin = require_roles(UserRole.ADMIN)

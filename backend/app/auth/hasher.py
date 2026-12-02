"""Memory-hard password hashing using Argon2id."""

import threading

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# Default Argon2id hasher: Type.ID, time_cost=3, memory_cost=65536 KiB, parallelism=4, hash_len=32
_DEFAULT_HASHER = PasswordHasher()
_DUMMY_HASH_LOCK = threading.Lock()
_DUMMY_HASH: str | None = None


def _get_dummy_hash(hasher: PasswordHasher) -> str:
    """Lazily compute a cached Argon2id hash for constant-time missing-user checks."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        with _DUMMY_HASH_LOCK:
            if _DUMMY_HASH is None:
                _DUMMY_HASH = _DEFAULT_HASHER.hash("academic-assistant-dummy-password")
    return _DUMMY_HASH


def hash_password(password: str, hasher: PasswordHasher | None = None) -> str:
    """Hash a plaintext password using Argon2id.

    Never logs or persists the plaintext password.
    """
    active_hasher = hasher or _DEFAULT_HASHER
    return active_hasher.hash(password)


def verify_password(
    password: str,
    hashed_password: str,
    hasher: PasswordHasher | None = None,
) -> bool:
    """Verify a plaintext password against an Argon2id hash.

    Returns True if valid, False if invalid or malformed hash.
    Never logs the plaintext password.
    """
    active_hasher = hasher or _DEFAULT_HASHER
    try:
        return active_hasher.verify(hashed_password, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def verify_dummy_password(password: str, hasher: PasswordHasher | None = None) -> None:
    """Perform constant-cost Argon2id work when a login username does not exist."""
    active_hasher = hasher or _DEFAULT_HASHER
    verify_password(password, _get_dummy_hash(active_hasher), hasher=active_hasher)

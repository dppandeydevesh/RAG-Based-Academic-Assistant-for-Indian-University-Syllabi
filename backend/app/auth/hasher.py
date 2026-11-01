"""Memory-hard password hashing using Argon2id."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# Default Argon2id hasher: Type.ID, time_cost=3, memory_cost=65536 KiB, parallelism=4, hash_len=32
_DEFAULT_HASHER = PasswordHasher()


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

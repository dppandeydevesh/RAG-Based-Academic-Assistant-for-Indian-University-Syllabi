"""SQLite persistence for local accounts and roles."""

import os
import re
import sqlite3
import threading
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path

from app.auth.errors import InvalidRoleError, UserAlreadyExistsError
from app.auth.models import StoredUser, UserRole

_USERNAME_PATTERN = re.compile(r"^[a-zA-Z0-9_.-]{1,100}$")


def _row_to_user(row: sqlite3.Row) -> StoredUser:
    """Convert a SQLite user row to a StoredUser model."""
    return StoredUser(
        username=row["username"],
        password_hash=row["password_hash"],
        role=UserRole(row["role"]),
        created_at=row["created_at"],
        disabled=bool(row["disabled"]),
        token_version=int(row["token_version"]),
    )


class UserStore:
    """Thread-safe SQLite storage of local user accounts and roles."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None
        self._init_db()

    def _harden_permissions(self) -> None:
        """Restrict SQLite database and sidecar permissions to the owner when on disk."""
        if str(self.db_path) == ":memory:":
            return
        for suffix in ("", "-wal", "-shm"):
            target = Path(f"{self.db_path}{suffix}")
            if target.exists():
                with suppress(OSError):
                    os.chmod(target, 0o600)

    def _get_conn(self) -> sqlite3.Connection:
        with self._lock:
            if self._conn is None:
                self._conn = sqlite3.connect(
                    self.db_path,
                    check_same_thread=False,
                    timeout=5.0,
                )
                self._conn.row_factory = sqlite3.Row
                self._conn.execute("PRAGMA foreign_keys = ON;")
                self._conn.execute("PRAGMA busy_timeout = 5000;")
                mode_row = self._conn.execute("PRAGMA journal_mode;").fetchone()
                current_mode = str(mode_row[0]).casefold() if mode_row else ""
                if str(self.db_path) != ":memory:" and current_mode != "wal":
                    self._conn.execute("PRAGMA journal_mode = WAL;")
            return self._conn

    def _init_db(self) -> None:
        with self._lock:
            conn = self._get_conn()
            with conn:
                conn.execute("BEGIN IMMEDIATE;")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS users (
                        username TEXT PRIMARY KEY,
                        password_hash TEXT NOT NULL,
                        role TEXT NOT NULL CHECK(role IN ('student', 'admin')),
                        created_at TEXT NOT NULL,
                        disabled INTEGER NOT NULL DEFAULT 0,
                        token_version INTEGER NOT NULL DEFAULT 0
                    );
                    """
                )
                existing_columns = {
                    row["name"] for row in conn.execute("PRAGMA table_info(users);").fetchall()
                }
                if "disabled" not in existing_columns:
                    conn.execute(
                        "ALTER TABLE users ADD COLUMN disabled INTEGER NOT NULL DEFAULT 0;"
                    )
                if "token_version" not in existing_columns:
                    conn.execute(
                        "ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0;"
                    )
            self._harden_permissions()

    def create_user(
        self,
        username: str,
        password_hash: str,
        role: UserRole | str,
    ) -> StoredUser:
        """Create a new user with an explicit role.

        Raises:
            InvalidRoleError: If role is not 'student' or 'admin'.
            UserAlreadyExistsError: If username already exists.
            ValueError: If username or password hash is invalid.
        """
        stripped = username.strip()
        if not _USERNAME_PATTERN.match(stripped):
            raise ValueError(
                "Username must be 1-100 characters and contain only "
                "letters, numbers, underscores, dots, or hyphens."
            )
        normalized_username = stripped.casefold()

        if not password_hash or not password_hash.strip():
            raise ValueError("Password hash must be a nonempty string.")

        if isinstance(role, str):
            try:
                role = UserRole(role.strip().casefold())
            except ValueError as exc:
                raise InvalidRoleError(
                    f"Role '{role}' is not supported. Must be 'student' or 'admin'."
                ) from exc

        created_at = datetime.now(UTC).isoformat()
        with self._lock:
            conn = self._get_conn()
            try:
                with conn:
                    conn.execute(
                        """
                        INSERT INTO users (
                            username, password_hash, role, created_at, disabled, token_version
                        )
                        VALUES (?, ?, ?, ?, 0, 0);
                        """,
                        (normalized_username, password_hash, role.value, created_at),
                    )
            except sqlite3.IntegrityError as exc:
                if "UNIQUE constraint failed" in str(exc) or "PRIMARY KEY" in str(exc):
                    raise UserAlreadyExistsError(
                        f"User '{normalized_username}' already exists."
                    ) from exc
                raise

        return StoredUser(
            username=normalized_username,
            password_hash=password_hash,
            role=role,
            created_at=created_at,
            disabled=False,
            token_version=0,
        )

    def get_user(self, username: str) -> StoredUser | None:
        """Find a user by username (case-insensitive)."""
        normalized_username = username.strip().casefold()
        with self._lock:
            conn = self._get_conn()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT username, password_hash, role, created_at, disabled, token_version
                FROM users
                WHERE username = ?;
                """,
                (normalized_username,),
            )
            row = cursor.fetchone()
            return _row_to_user(row) if row else None

    def list_users(self) -> list[StoredUser]:
        """List all stored users ordered by username."""
        with self._lock:
            conn = self._get_conn()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT username, password_hash, role, created_at, disabled, token_version
                FROM users
                ORDER BY username ASC;
                """
            )
            return [_row_to_user(row) for row in cursor.fetchall()]

    def set_user_disabled(self, username: str, disabled: bool) -> StoredUser | None:
        """Enable or disable a user account and bump token_version when disabling."""
        normalized_username = username.strip().casefold()
        with self._lock:
            conn = self._get_conn()
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE users
                    SET disabled = ?,
                        token_version = CASE
                            WHEN ? THEN token_version + 1
                            ELSE token_version
                        END
                    WHERE username = ?;
                    """,
                    (1 if disabled else 0, 1 if disabled else 0, normalized_username),
                )
                if cursor.rowcount == 0:
                    return None
            return self.get_user(normalized_username)

    def increment_token_version(self, username: str) -> int | None:
        """Increment a user's token_version to revoke previously issued tokens."""
        normalized_username = username.strip().casefold()
        with self._lock:
            conn = self._get_conn()
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE users
                    SET token_version = token_version + 1
                    WHERE username = ?;
                    """,
                    (normalized_username,),
                )
                if cursor.rowcount == 0:
                    return None
            user = self.get_user(normalized_username)
            return user.token_version if user is not None else None

    def delete_user(self, username: str) -> bool:
        """Delete a user account by username; returns True if a row was removed."""
        normalized_username = username.strip().casefold()
        with self._lock:
            conn = self._get_conn()
            with conn:
                cursor = conn.execute(
                    "DELETE FROM users WHERE username = ?;",
                    (normalized_username,),
                )
                return cursor.rowcount > 0

    def close(self) -> None:
        """Close SQLite database connection."""
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

"""SQLite persistence for local accounts and roles."""

import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from app.auth.errors import InvalidRoleError, UserAlreadyExistsError
from app.auth.models import StoredUser, UserRole

_USERNAME_PATTERN = re.compile(r"^[a-zA-Z0-9_.-]{1,100}$")


class UserStore:
    """Manages SQLite storage of users and roles."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn: sqlite3.Connection | None = None
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(self.db_path)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON;")
            self._conn.execute("PRAGMA journal_mode = WAL;")
        return self._conn

    def _init_db(self) -> None:
        conn = self._get_conn()
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('student', 'admin')),
                    created_at TEXT NOT NULL
                );
                """
            )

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
        conn = self._get_conn()
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO users (username, password_hash, role, created_at)
                    VALUES (?, ?, ?, ?);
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
        )

    def get_user(self, username: str) -> StoredUser | None:
        """Find a user by username (case-insensitive)."""
        normalized_username = username.strip().casefold()
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT username, password_hash, role, created_at
            FROM users
            WHERE username = ?;
            """,
            (normalized_username,),
        )
        row = cursor.fetchone()
        if not row:
            return None
        return StoredUser(
            username=row["username"],
            password_hash=row["password_hash"],
            role=UserRole(row["role"]),
            created_at=row["created_at"],
        )

    def list_users(self) -> list[StoredUser]:
        """List all stored users ordered by username."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT username, password_hash, role, created_at
            FROM users
            ORDER BY username ASC;
            """
        )
        return [
            StoredUser(
                username=row["username"],
                password_hash=row["password_hash"],
                role=UserRole(row["role"]),
                created_at=row["created_at"],
            )
            for row in cursor.fetchall()
        ]

    def close(self) -> None:
        """Close SQLite database connection."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None

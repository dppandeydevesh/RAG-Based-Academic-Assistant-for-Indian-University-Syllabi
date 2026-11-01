"""Local CLI for managing local SQLite accounts and roles."""

import argparse
import getpass
import sys
from pathlib import Path

from app.auth.errors import InvalidRoleError, UserAlreadyExistsError
from app.auth.hasher import hash_password
from app.auth.models import UserRole
from app.auth.store import UserStore
from app.config import Settings


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="academic-auth",
        description="Manage local SQLite accounts and roles for the Academic Assistant.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    create_parser = subparsers.add_parser(
        "create-user",
        help="Create a new local account with an explicit role (student or admin).",
    )
    create_parser.add_argument(
        "--username",
        required=True,
        help="Unique account username (alphanumeric, underscores, dots, hyphens).",
    )
    create_parser.add_argument(
        "--role",
        required=True,
        choices=["student", "admin"],
        help="Account role: student or admin.",
    )
    create_parser.add_argument(
        "--password",
        default=None,
        help="Plaintext password. If omitted, prompts securely without echoing.",
    )
    create_parser.add_argument(
        "--sqlite-path",
        type=Path,
        default=None,
        help="Optional override for the SQLite database path.",
    )

    list_parser = subparsers.add_parser(
        "list-users",
        help="List existing user accounts (never displays password hashes).",
    )
    list_parser.add_argument(
        "--sqlite-path",
        type=Path,
        default=None,
        help="Optional override for the SQLite database path.",
    )

    return parser


def create_user_cmd(args: argparse.Namespace) -> int:
    """Handle create-user CLI command."""
    db_path = args.sqlite_path or Settings().sqlite_path
    role_str = args.role.strip().lower()
    try:
        role = UserRole(role_str)
    except ValueError:
        sys.stderr.write(f"Error: Invalid role '{args.role}'. Must be 'student' or 'admin'.\n")
        return 1

    password = args.password
    if password is None:
        if not sys.stdin.isatty():
            sys.stderr.write(
                "Error: Non-interactive environment detected. Pass --password on CLI.\n"
            )
            return 1
        password = getpass.getpass("Password: ")
        confirm = getpass.getpass("Confirm password: ")
        if password != confirm:
            sys.stderr.write("Error: Passwords do not match.\n")
            return 1

    if len(password) < 8:
        sys.stderr.write("Error: Password must be at least 8 characters long.\n")
        return 1

    pw_hash = hash_password(password)
    del password  # Erase plaintext reference

    store = UserStore(db_path)
    try:
        user = store.create_user(args.username, pw_hash, role)
        sys.stdout.write(
            f"User '{user.username}' successfully created with role '{user.role.value}'.\n"
        )
        return 0
    except (UserAlreadyExistsError, InvalidRoleError, ValueError) as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return 1
    finally:
        store.close()


def list_users_cmd(args: argparse.Namespace) -> int:
    """Handle list-users CLI command."""
    db_path = args.sqlite_path or Settings().sqlite_path
    store = UserStore(db_path)
    try:
        users = store.list_users()
        if not users:
            sys.stdout.write("No users registered.\n")
            return 0
        sys.stdout.write(f"Found {len(users)} user(s):\n")
        for u in users:
            sys.stdout.write(
                f"  - username: {u.username:<20} role: {u.role.value:<10} created: {u.created_at}\n"
            )
        return 0
    finally:
        store.close()


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for academic-auth."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "create-user":
        return create_user_cmd(args)
    elif args.command == "list-users":
        return list_users_cmd(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())

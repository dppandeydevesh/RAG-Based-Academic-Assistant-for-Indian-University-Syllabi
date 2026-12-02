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

    for cmd_name, help_text in (
        ("disable-user", "Disable a local user account and revoke its active tokens."),
        ("enable-user", "Re-enable a previously disabled local user account."),
        ("revoke-tokens", "Revoke all active JWTs issued for a user."),
        ("delete-user", "Permanently delete a local user account."),
    ):
        cmd_parser = subparsers.add_parser(cmd_name, help=help_text)
        cmd_parser.add_argument("--username", required=True, help="Target account username.")
        cmd_parser.add_argument(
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

    if not sys.stdin.isatty():
        sys.stderr.write(
            "Error: create-user requires an interactive terminal for secure password entry.\n"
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
            status_label = "disabled" if u.disabled else "active"
            sys.stdout.write(
                f"  - username: {u.username:<20} role: {u.role.value:<10} "
                f"status: {status_label:<10} created: {u.created_at}\n"
            )
        return 0
    finally:
        store.close()


def _manage_account_cmd(args: argparse.Namespace) -> int:
    """Handle disable-user, enable-user, revoke-tokens, and delete-user commands."""
    db_path = args.sqlite_path or Settings().sqlite_path
    store = UserStore(db_path)
    try:
        if args.command == "disable-user":
            user = store.set_user_disabled(args.username, True)
            if user is None:
                sys.stderr.write(f"Error: User '{args.username}' not found.\n")
                return 1
            sys.stdout.write(f"User '{user.username}' disabled and active tokens revoked.\n")
            return 0
        if args.command == "enable-user":
            user = store.set_user_disabled(args.username, False)
            if user is None:
                sys.stderr.write(f"Error: User '{args.username}' not found.\n")
                return 1
            sys.stdout.write(f"User '{user.username}' enabled.\n")
            return 0
        if args.command == "revoke-tokens":
            version = store.increment_token_version(args.username)
            if version is None:
                sys.stderr.write(f"Error: User '{args.username}' not found.\n")
                return 1
            sys.stdout.write(
                f"Revoked tokens for user '{args.username.strip().casefold()}' "
                f"(token_version={version}).\n"
            )
            return 0
        if args.command == "delete-user":
            if not store.delete_user(args.username):
                sys.stderr.write(f"Error: User '{args.username}' not found.\n")
                return 1
            sys.stdout.write(f"User '{args.username.strip().casefold()}' deleted.\n")
            return 0
        return 1
    finally:
        store.close()


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for academic-auth."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "create-user":
        return create_user_cmd(args)
    if args.command == "list-users":
        return list_users_cmd(args)
    if args.command in {"disable-user", "enable-user", "revoke-tokens", "delete-user"}:
        return _manage_account_cmd(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())

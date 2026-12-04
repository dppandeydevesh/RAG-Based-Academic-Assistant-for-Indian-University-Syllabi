"""Optional environment-based provisioning for the local demo student account."""

import logging

from app.auth.errors import UserAlreadyExistsError
from app.auth.hasher import hash_password
from app.auth.models import UserRole
from app.auth.store import UserStore
from app.config import Settings

logger = logging.getLogger(__name__)


def ensure_demo_student(settings: Settings) -> None:
    """Create the configured student once, without resetting an existing password.

    Free hosting can lose its local SQLite file when an instance is replaced. When
    both demo credentials are configured, this function recreates only a missing
    student record on process startup. It never provisions an admin or logs secrets.
    """
    username = settings.demo_student_username
    configured_password = settings.demo_student_password
    if username is None or configured_password is None:
        return

    store = UserStore(settings.sqlite_path)
    try:
        existing_user = store.get_user(username)
        if existing_user is not None:
            if existing_user.role is not UserRole.STUDENT:
                raise RuntimeError("DEMO_STUDENT_USERNAME already belongs to a non-student account")
            return

        password_hash = hash_password(configured_password.get_secret_value())
        try:
            store.create_user(username, password_hash, UserRole.STUDENT)
        except UserAlreadyExistsError:
            # Another worker may have created the account after our initial lookup.
            raced_user = store.get_user(username)
            if raced_user is None or raced_user.role is not UserRole.STUDENT:
                raise
            return
        logger.info("Configured demo student account is ready.")
    finally:
        store.close()


def ensure_demo_admin(settings: Settings) -> None:
    """Create the configured admin only when absent, to support shell-free free hosting."""
    username = settings.demo_admin_username
    configured_password = settings.demo_admin_password
    if username is None or configured_password is None:
        return

    store = UserStore(settings.sqlite_path)
    try:
        existing_user = store.get_user(username)
        if existing_user is not None:
            if existing_user.role is not UserRole.ADMIN:
                raise RuntimeError("DEMO_ADMIN_USERNAME already belongs to a non-admin account")
            return

        password_hash = hash_password(configured_password.get_secret_value())
        try:
            store.create_user(username, password_hash, UserRole.ADMIN)
        except UserAlreadyExistsError:
            raced_user = store.get_user(username)
            if raced_user is None or raced_user.role is not UserRole.ADMIN:
                raise
            return
        logger.info("Configured demo admin account is ready.")
    finally:
        store.close()

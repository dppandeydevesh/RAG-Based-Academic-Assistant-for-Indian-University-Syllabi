"""Deterministic tests for SQLite authentication, role validation, and protected endpoints."""

import sqlite3
import sys
from datetime import timedelta
from pathlib import Path
from typing import Annotated

import pytest
from app.api.deps import get_generation_service, get_settings
from app.auth.cli import main as auth_cli_main
from app.auth.deps import get_user_store, require_admin
from app.auth.errors import (
    ExpiredTokenError,
    InvalidRoleError,
    InvalidTokenError,
    MissingJwtSecretError,
    UserAlreadyExistsError,
)
from app.auth.hasher import hash_password, verify_password
from app.auth.jwt import create_access_token, decode_access_token
from app.auth.models import AuthenticatedUser, UserRole
from app.auth.store import UserStore
from app.config import Settings
from app.generation.models import AskResponse
from app.ingestion.models import DocumentTags, DocumentType
from app.main import app
from app.retrieval.manifest import ManifestStore
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

TEST_SECRET = "test-secret-at-least-32-characters-long-for-jwt-signing"


@pytest.fixture
def test_db_path(tmp_path: Path) -> Path:
    return tmp_path / "test_auth.sqlite3"


@pytest.fixture
def user_store(test_db_path: Path) -> UserStore:
    store = UserStore(test_db_path)
    yield store
    store.close()


@pytest.fixture
def auth_settings(test_db_path: Path) -> Settings:
    return Settings(
        sqlite_path=test_db_path,
        jwt_secret=TEST_SECRET,
        jwt_algorithm="HS256",
        jwt_expire_minutes=60,
    )


# ---------------------------------------------------------------------------
# 1. Password storage and Argon2id verification
# ---------------------------------------------------------------------------


def test_password_hashing_and_verification():
    raw_password = "CorrectHorseBatteryStaple123!"
    pw_hash = hash_password(raw_password)

    # Must be memory-hard Argon2id format
    assert pw_hash.startswith("$argon2id$")
    assert raw_password not in pw_hash

    # Correct password verifies
    assert verify_password(raw_password, pw_hash) is True

    # Incorrect password fails verification
    assert verify_password("WrongPassword123!", pw_hash) is False

    # Empty and garbage hashes fail safely without raising unhandled exceptions
    assert verify_password(raw_password, "") is False
    assert verify_password(raw_password, "invalid_hash_string") is False


# ---------------------------------------------------------------------------
# 2. SQLite UserStore: creation, normalization, retrieval
# ---------------------------------------------------------------------------


def test_user_store_create_and_get(user_store: UserStore):
    pw_hash = hash_password("student_pass_123")
    user = user_store.create_user("Alice", pw_hash, UserRole.STUDENT)

    assert user.username == "alice"  # Normalized to lowercase
    assert user.role == UserRole.STUDENT
    assert user.password_hash == pw_hash
    assert user.created_at is not None

    # Retrieve case-insensitively
    fetched = user_store.get_user("ALICE")
    assert fetched is not None
    assert fetched.username == "alice"
    assert fetched.role == UserRole.STUDENT
    assert fetched.password_hash == pw_hash


def test_user_store_duplicate_username_raises(user_store: UserStore):
    pw_hash = hash_password("first_pass_123")
    user_store.create_user("charlie", pw_hash, UserRole.STUDENT)

    with pytest.raises(UserAlreadyExistsError, match="already exists"):
        user_store.create_user("CHARLIE", pw_hash, UserRole.ADMIN)


def test_user_store_invalid_role_raises(user_store: UserStore):
    pw_hash = hash_password("some_pass_123")
    with pytest.raises(InvalidRoleError, match="not supported"):
        user_store.create_user("bob", pw_hash, "faculty")

    with pytest.raises(InvalidRoleError, match="not supported"):
        user_store.create_user("root_user", pw_hash, "superuser")


def test_user_store_invalid_username_validation(user_store: UserStore):
    pw_hash = hash_password("valid_pass_123")

    with pytest.raises(ValueError, match="1-100 characters"):
        user_store.create_user("", pw_hash, UserRole.STUDENT)

    with pytest.raises(ValueError, match="1-100 characters"):
        user_store.create_user("user with spaces", pw_hash, UserRole.STUDENT)

    with pytest.raises(ValueError, match="Password hash must be a nonempty"):
        user_store.create_user("validuser", "", UserRole.STUDENT)


def test_user_store_db_check_constraint_enforces_roles(test_db_path: Path):
    store = UserStore(test_db_path)
    conn = store._get_conn()
    with pytest.raises(sqlite3.IntegrityError):
        with conn:
            conn.execute(
                "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
                ("bad_role_user", "hash", "unapproved_role", "2026-11-01T00:00:00Z"),
            )
    store.close()


# ---------------------------------------------------------------------------
# 3. JWT token issuance and claim validation
# ---------------------------------------------------------------------------


def test_jwt_encode_and_decode():
    token = create_access_token(
        username="alice",
        role=UserRole.STUDENT,
        secret_key=TEST_SECRET,
        expires_delta=timedelta(minutes=30),
    )
    assert isinstance(token, str)

    payload = decode_access_token(token, secret_key=TEST_SECRET)
    assert payload.sub == "alice"
    assert payload.role == UserRole.STUDENT
    assert payload.exp > payload.iat


def test_jwt_missing_secret_raises():
    with pytest.raises(MissingJwtSecretError, match="not configured"):
        create_access_token(
            username="alice",
            role=UserRole.STUDENT,
            secret_key=None,
            expires_delta=timedelta(minutes=30),
        )

    with pytest.raises(MissingJwtSecretError, match="not configured"):
        decode_access_token("some.jwt.token", secret_key="")


def test_jwt_expired_token_raises():
    expired_token = create_access_token(
        username="alice",
        role=UserRole.STUDENT,
        secret_key=TEST_SECRET,
        expires_delta=timedelta(seconds=-10),  # expired 10 seconds ago
    )
    with pytest.raises(ExpiredTokenError, match="expired"):
        decode_access_token(expired_token, secret_key=TEST_SECRET)


def test_jwt_invalid_signature_raises():
    token = create_access_token(
        username="alice",
        role=UserRole.STUDENT,
        secret_key=TEST_SECRET,
        expires_delta=timedelta(minutes=30),
    )
    wrong_secret = "different-secret-key-at-least-32-chars-long-987"
    with pytest.raises(InvalidTokenError):
        decode_access_token(token, secret_key=wrong_secret)


def test_jwt_tampered_payload_raises():
    token = create_access_token(
        username="alice",
        role=UserRole.STUDENT,
        secret_key=TEST_SECRET,
        expires_delta=timedelta(minutes=30),
    )
    # Corrupt last character
    tampered = token[:-2] + ("a" if token[-2] != "a" else "b") + token[-1]
    with pytest.raises(InvalidTokenError):
        decode_access_token(tampered, secret_key=TEST_SECRET)


# ---------------------------------------------------------------------------
# 4. API Login endpoint tests
# ---------------------------------------------------------------------------


def test_api_login_success(test_db_path: Path, auth_settings: Settings):
    store = UserStore(test_db_path)
    store.create_user("student1", hash_password("StudentPass123!"), UserRole.STUDENT)
    store.close()

    app.dependency_overrides[get_settings] = lambda: auth_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(test_db_path)
    try:
        client = TestClient(app)
        response = client.post(
            "/auth/login",
            json={"username": "student1", "password": "StudentPass123!"},
        )
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"
        assert data["role"] == "student"
        assert data["expires_in"] == 3600

        # Verify returned token decodes properly
        payload = decode_access_token(data["access_token"], secret_key=TEST_SECRET)
        assert payload.sub == "student1"
        assert payload.role == UserRole.STUDENT
    finally:
        app.dependency_overrides.clear()


def test_api_login_wrong_password_returns_401(test_db_path: Path, auth_settings: Settings):
    store = UserStore(test_db_path)
    store.create_user("student1", hash_password("StudentPass123!"), UserRole.STUDENT)
    store.close()

    app.dependency_overrides[get_settings] = lambda: auth_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(test_db_path)
    try:
        client = TestClient(app)
        response = client.post(
            "/auth/login",
            json={"username": "student1", "password": "WrongPassword!"},
        )
        assert response.status_code == 401
        assert "Invalid username or password" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_api_login_nonexistent_user_returns_401(test_db_path: Path, auth_settings: Settings):
    app.dependency_overrides[get_settings] = lambda: auth_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(test_db_path)
    try:
        client = TestClient(app)
        response = client.post(
            "/auth/login",
            json={"username": "nonexistent_user", "password": "AnyPassword123!"},
        )
        assert response.status_code == 401
        assert "Invalid username or password" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_api_login_missing_jwt_secret_returns_500(test_db_path: Path):
    store = UserStore(test_db_path)
    store.create_user("student1", hash_password("StudentPass123!"), UserRole.STUDENT)
    store.close()

    no_secret_settings = Settings(sqlite_path=test_db_path, jwt_secret=None)
    app.dependency_overrides[get_settings] = lambda: no_secret_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(test_db_path)
    try:
        client = TestClient(app)
        response = client.post(
            "/auth/login",
            json={"username": "student1", "password": "StudentPass123!"},
        )
        assert response.status_code == 500
        detail = response.json()["detail"]
        assert "JWT secret is not configured on the server" in detail
        assert "JWT_SECRET" in detail
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 5. Protected /ask endpoint and role gating
# ---------------------------------------------------------------------------


def test_protected_ask_with_valid_student_token(test_db_path: Path, auth_settings: Settings):
    store = UserStore(test_db_path)
    store.create_user("student_user", hash_password("StudentPass123!"), UserRole.STUDENT)
    store.close()

    token = create_access_token(
        username="student_user",
        role=UserRole.STUDENT,
        secret_key=TEST_SECRET,
        expires_delta=timedelta(minutes=30),
    )

    class MockGenerationService:
        def answer(self, **kwargs):
            return AskResponse(
                query="What is normalization?",
                answer="Normalization reduces redundancy.",
                citations=[],
                refused=False,
            )

    app.dependency_overrides[get_settings] = lambda: auth_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(test_db_path)
    app.dependency_overrides[get_generation_service] = lambda: MockGenerationService()
    try:
        client = TestClient(app)
        response = client.post(
            "/ask",
            json={"query": "What is normalization?"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert response.json()["answer"] == "Normalization reduces redundancy."
    finally:
        app.dependency_overrides.clear()


def test_protected_ask_with_valid_admin_token(test_db_path: Path, auth_settings: Settings):
    store = UserStore(test_db_path)
    store.create_user("admin_user", hash_password("AdminPass123!"), UserRole.ADMIN)
    store.close()

    token = create_access_token(
        username="admin_user",
        role=UserRole.ADMIN,
        secret_key=TEST_SECRET,
        expires_delta=timedelta(minutes=30),
    )

    class MockGenerationService:
        def answer(self, **kwargs):
            return AskResponse(
                query="Admin test query",
                answer="Admin answered.",
                citations=[],
                refused=False,
            )

    app.dependency_overrides[get_settings] = lambda: auth_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(test_db_path)
    app.dependency_overrides[get_generation_service] = lambda: MockGenerationService()
    try:
        client = TestClient(app)
        response = client.post(
            "/ask",
            json={"query": "Admin test query"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert response.json()["answer"] == "Admin answered."
    finally:
        app.dependency_overrides.clear()


def test_protected_ask_missing_token_returns_401(test_db_path: Path, auth_settings: Settings):
    app.dependency_overrides[get_settings] = lambda: auth_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(test_db_path)
    try:
        client = TestClient(app)
        response = client.post(
            "/ask",
            json={"query": "What is normalization?"},
        )
        assert response.status_code == 401
        assert "Missing authentication credentials" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_protected_ask_invalid_signature_returns_401(test_db_path: Path, auth_settings: Settings):
    wrong_secret_token = create_access_token(
        username="student1",
        role=UserRole.STUDENT,
        secret_key="completely-different-signing-secret-key-123",
        expires_delta=timedelta(minutes=30),
    )

    app.dependency_overrides[get_settings] = lambda: auth_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(test_db_path)
    try:
        client = TestClient(app)
        response = client.post(
            "/ask",
            json={"query": "What is normalization?"},
            headers={"Authorization": f"Bearer {wrong_secret_token}"},
        )
        assert response.status_code == 401
        assert "Invalid authentication token" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_protected_ask_expired_token_returns_401(test_db_path: Path, auth_settings: Settings):
    expired_token = create_access_token(
        username="student1",
        role=UserRole.STUDENT,
        secret_key=TEST_SECRET,
        expires_delta=timedelta(seconds=-30),
    )

    app.dependency_overrides[get_settings] = lambda: auth_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(test_db_path)
    try:
        client = TestClient(app)
        response = client.post(
            "/ask",
            json={"query": "What is normalization?"},
            headers={"Authorization": f"Bearer {expired_token}"},
        )
        assert response.status_code == 401
        assert "Authentication token has expired" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_role_denial_admin_dependency(test_db_path: Path, auth_settings: Settings):
    """Verify require_admin rejects student tokens with 403 Forbidden."""
    store = UserStore(test_db_path)
    store.create_user("student_denied", hash_password("Pass123!"), UserRole.STUDENT)
    store.create_user("admin_allowed", hash_password("Pass123!"), UserRole.ADMIN)
    store.close()

    student_token = create_access_token(
        username="student_denied",
        role=UserRole.STUDENT,
        secret_key=TEST_SECRET,
        expires_delta=timedelta(minutes=30),
    )
    admin_token = create_access_token(
        username="admin_allowed",
        role=UserRole.ADMIN,
        secret_key=TEST_SECRET,
        expires_delta=timedelta(minutes=30),
    )

    # Temporary test route gated strictly by require_admin
    test_app = FastAPI()
    test_app.dependency_overrides[get_settings] = lambda: auth_settings
    test_app.dependency_overrides[get_user_store] = lambda: UserStore(test_db_path)

    @test_app.post("/admin-only")
    def admin_endpoint(user: Annotated[AuthenticatedUser, Depends(require_admin)]):
        return {"status": "ok", "user": user.username}

    client = TestClient(test_app)

    # Student calling admin endpoint -> 403 Forbidden
    response_student = client.post(
        "/admin-only",
        headers={"Authorization": f"Bearer {student_token}"},
    )
    assert response_student.status_code == 403
    assert "Insufficient permissions for role 'student'" in response_student.json()["detail"]

    # Admin calling admin endpoint -> 200 OK
    response_admin = client.post(
        "/admin-only",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert response_admin.status_code == 200
    assert response_admin.json()["user"] == "admin_allowed"


def test_public_subjects_does_not_require_auth(auth_settings: Settings):
    app.dependency_overrides[get_settings] = lambda: auth_settings
    try:
        client = TestClient(app)
        response = client.get("/subjects")
        assert response.status_code == 200
        assert "subjects" in response.json()
    finally:
        app.dependency_overrides.clear()


def test_ingest_route_requires_auth_and_no_alternative_routes():
    client = TestClient(app)
    # /ingest is protected and returns 401 without credentials
    response = client.post("/ingest")
    assert response.status_code == 401
    # Verify no alternative or unauthenticated ingestion endpoints exist
    assert client.post("/upload").status_code == 404
    assert client.post("/api/ingest").status_code == 404


# ---------------------------------------------------------------------------
# 6. SQLite Schema Coexistence with ManifestStore
# ---------------------------------------------------------------------------


def test_sqlite_coexistence_with_manifest_store(tmp_path: Path):
    shared_db = tmp_path / "shared_metadata.sqlite3"

    # Step 1: ManifestStore initializes and records manifest
    manifest_store = ManifestStore(shared_db)
    manifest_store.validate_or_set_index_compatibility(
        provider="gemini",
        model="gemini-embedding-001",
        dimension=768,
    )
    tags = DocumentTags(
        subject="Database Management Systems",
        doc_type=DocumentType.NOTES,
        unit=1,
        year=2026,
    )
    rep_key = manifest_store.compute_replacement_key("sample.pdf", tags)
    manifest_store.record_manifest(
        replacement_key=rep_key,
        source_file="sample.pdf",
        tags=tags,
        document_id="doc-sha-123",
        content_sha256="content-sha-123",
        chunk_ids=["chk-1", "chk-2"],
        provider="gemini",
        model="gemini-embedding-001",
        dimension=768,
    )

    # Step 2: UserStore initializes on the exact same SQLite database
    user_store = UserStore(shared_db)
    user = user_store.create_user("student_user", hash_password("Pass123!"), UserRole.STUDENT)
    assert user.username == "student_user"

    # Step 3: Verify ManifestStore data is completely untouched and readable
    stored_manifest = manifest_store.get_manifest(rep_key)
    assert stored_manifest is not None
    assert stored_manifest.source_file == "sample.pdf"
    assert stored_manifest.chunk_count == 2

    # Step 4: Verify UserStore can still read the user
    stored_user = user_store.get_user("student_user")
    assert stored_user is not None
    assert stored_user.role == UserRole.STUDENT

    # Step 5: Check SQLite tables in the shared database
    conn = sqlite3.connect(shared_db)
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    tables = [row[0] for row in cursor.fetchall()]
    assert "document_manifests" in tables
    assert "index_metadata" in tables
    assert "users" in tables
    conn.close()

    manifest_store.close()
    user_store.close()


# ---------------------------------------------------------------------------
# 7. Local CLI tests
# ---------------------------------------------------------------------------


def test_auth_cli_create_and_list_users(tmp_path: Path, capsys, monkeypatch):
    cli_db = tmp_path / "cli_users.sqlite3"

    class InteractiveInput:
        def isatty(self) -> bool:
            return True

    monkeypatch.setattr(sys, "stdin", InteractiveInput())
    passwords = iter(
        [
            "SecretPassword123!",
            "SecretPassword123!",
            "AdminSecretPassword123!",
            "AdminSecretPassword123!",
            "AnotherPassword123!",
            "AnotherPassword123!",
            "short",
            "short",
        ]
    )
    monkeypatch.setattr("app.auth.cli.getpass.getpass", lambda _prompt: next(passwords))

    # Create student account via CLI
    rc_student = auth_cli_main(
        [
            "create-user",
            "--username",
            "cli_student",
            "--role",
            "student",
            "--sqlite-path",
            str(cli_db),
        ]
    )
    assert rc_student == 0
    captured = capsys.readouterr()
    assert "successfully created with role 'student'" in captured.out
    assert "SecretPassword123!" not in captured.out

    # Create admin account via CLI
    rc_admin = auth_cli_main(
        [
            "create-user",
            "--username",
            "cli_admin",
            "--role",
            "admin",
            "--sqlite-path",
            str(cli_db),
        ]
    )
    assert rc_admin == 0

    # Duplicate username should fail with exit code 1
    rc_duplicate = auth_cli_main(
        [
            "create-user",
            "--username",
            "CLI_STUDENT",
            "--role",
            "student",
            "--sqlite-path",
            str(cli_db),
        ]
    )
    assert rc_duplicate == 1
    captured = capsys.readouterr()
    assert "already exists" in captured.err

    # Short password should fail with exit code 1
    rc_short = auth_cli_main(
        [
            "create-user",
            "--username",
            "short_pw_user",
            "--role",
            "student",
            "--sqlite-path",
            str(cli_db),
        ]
    )
    assert rc_short == 1
    captured = capsys.readouterr()
    assert "at least 8 characters" in captured.err

    # List users via CLI
    rc_list = auth_cli_main(
        [
            "list-users",
            "--sqlite-path",
            str(cli_db),
        ]
    )
    assert rc_list == 0
    captured_list = capsys.readouterr()
    assert "cli_student" in captured_list.out
    assert "cli_admin" in captured_list.out
    assert "student" in captured_list.out
    assert "admin" in captured_list.out
    # Crucial: password hashes or plaintext must NEVER appear in output
    assert "$argon2id$" not in captured_list.out
    assert "SecretPassword123!" not in captured_list.out


def test_auth_cli_rejects_noninteractive_password_entry(tmp_path: Path, monkeypatch, capsys):
    class NonInteractiveInput:
        def isatty(self) -> bool:
            return False

    monkeypatch.setattr(sys, "stdin", NonInteractiveInput())
    result = auth_cli_main(
        [
            "create-user",
            "--username",
            "cli_student",
            "--role",
            "student",
            "--sqlite-path",
            str(tmp_path / "users.sqlite3"),
        ]
    )
    captured = capsys.readouterr()
    assert result == 1
    assert "interactive terminal" in captured.err


def test_user_store_dependency_closes_connection(auth_settings: Settings):
    dependency = get_user_store(auth_settings)
    store = next(dependency)
    store._get_conn()
    assert store._conn is not None

    with pytest.raises(StopIteration):
        next(dependency)

    assert store._conn is None


def test_jwt_settings_reject_short_secret_and_non_hs256_algorithm():
    with pytest.raises(ValueError, match="at least 32 UTF-8 bytes"):
        Settings(jwt_secret="too-short")
    with pytest.raises(ValueError):
        Settings(jwt_algorithm="none")


def test_disabled_user_and_revoked_token_version_are_rejected(auth_settings: Settings):
    from app.auth.jwt import decode_access_token
    from app.auth.store import UserStore

    store = UserStore(auth_settings.sqlite_path)
    store.create_user("revoked_user", hash_password("StudentPass123!"), UserRole.STUDENT)
    store.close()

    app.dependency_overrides[get_settings] = lambda: auth_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(auth_settings.sqlite_path)
    try:
        client = TestClient(app)
        login_res = client.post(
            "/auth/login",
            json={"username": "revoked_user", "password": "StudentPass123!"},
        )
        assert login_res.status_code == 200
        token = login_res.json()["access_token"]

        # Revoke token version directly
        store = UserStore(auth_settings.sqlite_path)
        assert store.increment_token_version("revoked_user") == 1
        store.close()
        assert (
            client.post(
                "/ask",
                headers={"Authorization": f"Bearer {token}"},
                json={"query": "hello"},
            ).status_code
            == 401
        )

        # Disabled user cannot log in or use newly/previously issued tokens
        store = UserStore(auth_settings.sqlite_path)
        store.set_user_disabled("revoked_user", True)
        store.close()
        assert (
            client.post(
                "/auth/login",
                json={"username": "revoked_user", "password": "StudentPass123!"},
            ).status_code
            == 401
        )
        with pytest.raises(Exception, match="Unsupported JWT algorithm"):
            decode_access_token(token, auth_settings.jwt_secret, algorithm="none")
    finally:
        app.dependency_overrides.clear()


def test_concurrent_login_threads_do_not_hit_sqlite_thread_error(auth_settings: Settings):
    from concurrent.futures import ThreadPoolExecutor

    from app.auth.store import UserStore

    store = UserStore(auth_settings.sqlite_path)
    store.create_user("concurrent_user", hash_password("StudentPass123!"), UserRole.STUDENT)
    store.close()

    app.dependency_overrides[get_settings] = lambda: auth_settings
    try:
        client = TestClient(app)

        def _do_login(_idx: int) -> int:
            resp = client.post(
                "/auth/login",
                json={"username": "concurrent_user", "password": "StudentPass123!"},
            )
            return resp.status_code

        with ThreadPoolExecutor(max_workers=8) as pool:
            statuses = list(pool.map(_do_login, range(8)))
        assert statuses == [200] * 8
    finally:
        app.dependency_overrides.clear()

"""Deterministic offline tests for the protected admin ingestion endpoint."""

import io
import os
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import MagicMock

import app.api.deps as api_deps
import pytest
from app.api.deps import get_index_pipeline, get_settings
from app.auth.deps import get_user_store
from app.auth.hasher import hash_password
from app.auth.jwt import create_access_token
from app.auth.models import UserRole
from app.auth.store import UserStore
from app.config import Settings
from app.main import app
from app.retrieval.errors import (
    EmbeddingProviderError,
    EmbeddingTimeoutError,
    MissingApiKeyError,
    RateLimitError,
)
from app.retrieval.indexer import IndexPipeline
from app.retrieval.manifest import ManifestStore
from fastapi.testclient import TestClient

TEST_SECRET = "test-secret-at-least-32-characters-long-for-jwt-signing"


@pytest.fixture
def ingest_settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        cache_dir=tmp_path / "cache" / "ingestion",
        ocr_enabled=False,
        chunk_size=64,
        chunk_overlap=16,
        embedding_provider="fake",
        embedding_cache_dir=tmp_path / "cache" / "embeddings",
        qdrant_path=tmp_path / "qdrant",
        sqlite_path=tmp_path / "metadata.sqlite3",
        gemini_embedding_dim=32,
        local_embedding_dim=32,
        jwt_secret=TEST_SECRET,
        jwt_algorithm="HS256",
        jwt_expire_minutes=60,
        max_file_mb=5,
    )


@pytest.fixture
def test_stores(ingest_settings: Settings):
    user_store = UserStore(ingest_settings.sqlite_path)
    user_store.create_user("admin_user", hash_password("AdminPass123!"), UserRole.ADMIN)
    user_store.create_user("student_user", hash_password("StudentPass123!"), UserRole.STUDENT)
    user_store.close()


@pytest.fixture
def admin_token() -> str:
    return create_access_token(
        username="admin_user",
        role=UserRole.ADMIN,
        secret_key=TEST_SECRET,
        expires_delta=timedelta(minutes=30),
    )


@pytest.fixture
def student_token() -> str:
    return create_access_token(
        username="student_user",
        role=UserRole.STUDENT,
        secret_key=TEST_SECRET,
        expires_delta=timedelta(minutes=30),
    )


@pytest.fixture
def sample_pdf(pdf_factory) -> Path:
    return pdf_factory(
        [
            "Unit 1: Relational Model\nRelational databases organize data into tables of rows.",
            "Unit 1: Constraints\nPrimary and foreign keys guarantee entity integrity.",
        ],
        name="database_notes.pdf",
    )


@pytest.fixture
def sample_docx(docx_factory) -> Path:
    return docx_factory(
        [
            "Unit 1: Relational Algebra\nRelational algebra defines mathematical query operations.",
            "Unit 1: Query Optimization\nRelational expressions are optimized into logical plans.",
        ],
        name="database_notes.docx",
    )


# ---------------------------------------------------------------------------
# 1. Successful Admin Ingestion (PDF & DOCX)
# ---------------------------------------------------------------------------


def test_admin_ingest_pdf_success(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
    sample_pdf: Path,
):
    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    try:
        client = TestClient(app)
        with sample_pdf.open("rb") as f:
            response = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {admin_token}"},
                data={
                    "subject": "Soft Computing",
                    "doc_type": "notes",
                    "unit": "1",
                    "year": "2026",
                },
                files={"file": ("database_notes.pdf", f, "application/pdf")},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "indexed"
        assert data["source_file"] == "database_notes.pdf"
        assert len(data["document_id"]) == 64
        assert data["chunks_indexed"] >= 1
        assert data["chunks_total"] >= 1
        assert data["replaced_chunks"] == 0
        assert isinstance(data["warnings"], list)

        # Verify SQLite manifest was stored
        manifest_store = ManifestStore(ingest_settings.sqlite_path)
        manifests = manifest_store.list_manifests()
        assert len(manifests) == 1
        assert manifests[0].source_file == "database_notes.pdf"
        assert manifests[0].subject == "Soft Computing"
        manifest_store.close()
    finally:
        app.dependency_overrides.clear()


def test_admin_ingest_docx_success(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
    sample_docx: Path,
):
    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    try:
        client = TestClient(app)
        with sample_docx.open("rb") as f:
            response = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {admin_token}"},
                data={
                    "subject": "Soft Computing",
                    "doc_type": "notes",
                    "unit": "1",
                    "year": "2026",
                },
                files={
                    "file": (
                        "database_notes.docx",
                        f,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
            )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "indexed"
        assert data["source_file"] == "database_notes.docx"
        assert data["chunks_indexed"] >= 1
        # DOCX extraction emits logical page warnings
        assert any("DOCX page numbers are logical" in w for w in data["warnings"])
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 2. Idempotent Repeat Ingestion & Replacement of Changed Content
# ---------------------------------------------------------------------------


def test_admin_ingest_repeat_returns_unchanged(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
    sample_pdf: Path,
):
    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    try:
        client = TestClient(app)

        # Initial ingestion
        with sample_pdf.open("rb") as f:
            res1 = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {admin_token}"},
                data={"subject": "Soft Computing", "doc_type": "notes"},
                files={"file": ("database_notes.pdf", f, "application/pdf")},
            )
        assert res1.status_code == 200
        assert res1.json()["status"] == "indexed"

        # Repeat identical ingestion
        with sample_pdf.open("rb") as f:
            res2 = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {admin_token}"},
                data={"subject": "Soft Computing", "doc_type": "notes"},
                files={"file": ("database_notes.pdf", f, "application/pdf")},
            )
        assert res2.status_code == 200
        data2 = res2.json()
        assert data2["status"] == "unchanged"
        assert data2["chunks_indexed"] == 0
        assert data2["chunks_total"] == res1.json()["chunks_total"]
        assert data2["replaced_chunks"] == 0
    finally:
        app.dependency_overrides.clear()


def test_admin_ingest_replacement_modified_content(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
    pdf_factory,
):
    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    try:
        client = TestClient(app)

        # Version 1
        pdf_v1 = pdf_factory(["Unit 1: Initial Content\nFirst edition text."], name="notes.pdf")
        with pdf_v1.open("rb") as f:
            res1 = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {admin_token}"},
                data={"subject": "Soft Computing", "doc_type": "notes"},
                files={"file": ("notes.pdf", f, "application/pdf")},
            )
        assert res1.status_code == 200
        assert res1.json()["status"] == "indexed"

        # Version 2 with modified content under same replacement key
        pdf_v2 = pdf_factory(["Unit 1: Updated Content\nSecond edition text."], name="notes.pdf")
        with pdf_v2.open("rb") as f:
            res2 = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {admin_token}"},
                data={"subject": "Soft Computing", "doc_type": "notes"},
                files={"file": ("notes.pdf", f, "application/pdf")},
            )
        assert res2.status_code == 200
        data2 = res2.json()
        assert data2["status"] == "replaced"
        assert data2["chunks_indexed"] >= 1
        assert data2["replaced_chunks"] >= 1
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 3. Role Gating & Authentication Verification
# ---------------------------------------------------------------------------


def test_ingest_student_denial_returns_403(
    ingest_settings: Settings,
    test_stores,
    student_token: str,
    sample_pdf: Path,
):
    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    try:
        client = TestClient(app)
        with sample_pdf.open("rb") as f:
            response = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {student_token}"},
                data={"subject": "Soft Computing", "doc_type": "notes"},
                files={"file": ("database_notes.pdf", f, "application/pdf")},
            )
        assert response.status_code == 403
        assert "Insufficient permissions for role 'student'" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_ingest_missing_credentials_returns_401(sample_pdf: Path):
    client = TestClient(app)
    with sample_pdf.open("rb") as f:
        response = client.post(
            "/ingest",
            data={"subject": "Soft Computing", "doc_type": "notes"},
            files={"file": ("database_notes.pdf", f, "application/pdf")},
        )
    assert response.status_code == 401


def test_ingest_checks_auth_before_parsing_malformed_multipart():
    """Unauthenticated malformed uploads are rejected before multipart parsing."""
    client = TestClient(app)
    response = client.post(
        "/ingest",
        content=b"not a multipart body",
        headers={"Content-Type": "multipart/form-data; boundary=missing-boundary"},
    )
    assert response.status_code == 401
    assert "Missing authentication credentials" in response.json()["detail"]


def test_ingest_invalid_signature_returns_401(
    ingest_settings: Settings,
    sample_pdf: Path,
):
    fake_token = create_access_token(
        username="admin_user",
        role=UserRole.ADMIN,
        secret_key="completely-wrong-untrusted-secret-key-12345",
        expires_delta=timedelta(minutes=30),
    )
    app.dependency_overrides[get_settings] = lambda: ingest_settings
    try:
        client = TestClient(app)
        with sample_pdf.open("rb") as f:
            response = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {fake_token}"},
                data={"subject": "Soft Computing", "doc_type": "notes"},
                files={"file": ("database_notes.pdf", f, "application/pdf")},
            )
        assert response.status_code == 401
        assert "Invalid authentication token" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_ingest_expired_token_returns_401(
    ingest_settings: Settings,
    test_stores,
    sample_pdf: Path,
):
    expired_token = create_access_token(
        username="admin_user",
        role=UserRole.ADMIN,
        secret_key=TEST_SECRET,
        expires_delta=timedelta(seconds=-10),
    )
    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    try:
        client = TestClient(app)
        with sample_pdf.open("rb") as f:
            response = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {expired_token}"},
                data={"subject": "Soft Computing", "doc_type": "notes"},
                files={"file": ("database_notes.pdf", f, "application/pdf")},
            )
        assert response.status_code == 401
        assert "Authentication token has expired" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 4. Form and Tag Validation
# ---------------------------------------------------------------------------


def test_ingest_invalid_subject_validation(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
    sample_pdf: Path,
):
    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    try:
        client = TestClient(app)
        with sample_pdf.open("rb") as f:
            response = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {admin_token}"},
                data={"subject": "Nonexistent University Subject", "doc_type": "notes"},
                files={"file": ("database_notes.pdf", f, "application/pdf")},
            )
        assert response.status_code == 400
        assert "not one of the configured subjects" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_ingest_invalid_doc_type_validation(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
    sample_pdf: Path,
):
    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    try:
        client = TestClient(app)
        with sample_pdf.open("rb") as f:
            response = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {admin_token}"},
                data={"subject": "Soft Computing", "doc_type": "research_paper"},
                files={"file": ("database_notes.pdf", f, "application/pdf")},
            )
        assert response.status_code == 400
        assert "Invalid doc_type" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_ingest_invalid_unit_validation(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
    sample_pdf: Path,
):
    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    try:
        client = TestClient(app)
        with sample_pdf.open("rb") as f:
            response = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {admin_token}"},
                data={
                    "subject": "Soft Computing",
                    "doc_type": "notes",
                    "unit": "105",  # > 99
                },
                files={"file": ("database_notes.pdf", f, "application/pdf")},
            )
        assert response.status_code == 422
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 5. Filename Validation, Sanitization & Size Constraints
# ---------------------------------------------------------------------------


def test_ingest_empty_file_returns_400(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
):
    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    try:
        client = TestClient(app)
        empty_stream = io.BytesIO(b"")
        response = client.post(
            "/ingest",
            headers={"Authorization": f"Bearer {admin_token}"},
            data={"subject": "Soft Computing", "doc_type": "notes"},
            files={"file": ("empty.pdf", empty_stream, "application/pdf")},
        )
        assert response.status_code == 400
        assert "empty (0 bytes)" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_ingest_unsupported_extension_returns_400(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
):
    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    try:
        client = TestClient(app)
        stream = io.BytesIO(b"print('hello world')")
        response = client.post(
            "/ingest",
            headers={"Authorization": f"Bearer {admin_token}"},
            data={"subject": "Soft Computing", "doc_type": "notes"},
            files={"file": ("script.py", stream, "text/plain")},
        )
        assert response.status_code == 400
        assert "Only .pdf and .docx documents are supported" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_ingest_backslash_in_filename_rejected(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
):
    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    try:
        client = TestClient(app)
        stream = io.BytesIO(b"%PDF-1.4 dummy")
        response = client.post(
            "/ingest",
            headers={"Authorization": f"Bearer {admin_token}"},
            data={"subject": "Soft Computing", "doc_type": "notes"},
            files={"file": ("sub\\dir\\notes.pdf", stream, "application/pdf")},
        )
        assert response.status_code == 400
        assert "backslashes" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_ingest_path_traversal_filename_sanitized(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
    sample_pdf: Path,
):
    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    try:
        client = TestClient(app)
        with sample_pdf.open("rb") as f:
            response = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {admin_token}"},
                data={"subject": "Soft Computing", "doc_type": "notes"},
                files={"file": ("../../etc/database_notes.pdf", f, "application/pdf")},
            )
        assert response.status_code == 200
        # Preserves only the sanitized basename without directory components
        assert response.json()["source_file"] == "database_notes.pdf"
    finally:
        app.dependency_overrides.clear()


def test_ingest_oversize_file_returns_413(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
):
    # Set limit to 1 MB for testing
    low_limit_settings = ingest_settings.model_copy(update={"max_file_mb": 1})
    app.dependency_overrides[get_settings] = lambda: low_limit_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(low_limit_settings.sqlite_path)
    try:
        client = TestClient(app)
        # Create 1.5 MB dummy stream
        oversize_stream = io.BytesIO(b"A" * int(1.5 * 1024 * 1024))
        response = client.post(
            "/ingest",
            headers={"Authorization": f"Bearer {admin_token}"},
            data={"subject": "Soft Computing", "doc_type": "notes"},
            files={"file": ("large_notes.pdf", oversize_stream, "application/pdf")},
        )
        assert response.status_code == 413
        assert "exceeds the maximum allowed size" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_ingest_corrupted_pdf_returns_400(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
):
    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    try:
        client = TestClient(app)
        corrupted_bytes = io.BytesIO(b"%PDF-1.4 completely invalid corrupted bytes \x00\xff")
        response = client.post(
            "/ingest",
            headers={"Authorization": f"Bearer {admin_token}"},
            data={"subject": "Soft Computing", "doc_type": "notes"},
            files={"file": ("corrupt.pdf", corrupted_bytes, "application/pdf")},
        )
        assert response.status_code == 400
        assert "damaged or mislabeled" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 6. Temporary Directory Cleanup Guarantee
# ---------------------------------------------------------------------------


def test_ingest_cleans_up_temp_directory(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
    sample_pdf: Path,
):
    created_temp_dirs: list[str] = []
    real_mkdtemp = tempfile.mkdtemp

    def spy_mkdtemp(*args, **kwargs):
        d = real_mkdtemp(*args, **kwargs)
        created_temp_dirs.append(d)
        return d

    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    try:
        import app.api.routes as routes_module

        routes_module.tempfile.mkdtemp = spy_mkdtemp

        client = TestClient(app)
        with sample_pdf.open("rb") as f:
            response = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {admin_token}"},
                data={"subject": "Soft Computing", "doc_type": "notes"},
                files={"file": ("database_notes.pdf", f, "application/pdf")},
            )
        assert response.status_code == 200

        # Verify temporary directory was removed
        assert len(created_temp_dirs) == 1
        assert not os.path.exists(created_temp_dirs[0])
    finally:
        routes_module.tempfile.mkdtemp = real_mkdtemp
        app.dependency_overrides.clear()


def test_index_pipeline_dependency_closes_resources_on_partial_setup_failure(
    ingest_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
):
    embedding_client = MagicMock()

    monkeypatch.setattr(
        api_deps,
        "create_embedding_client",
        lambda settings, use_cache: embedding_client,
    )

    def fail_to_create_vector_store(settings):
        raise RuntimeError("vector store setup failed")

    monkeypatch.setattr(api_deps, "create_vector_store", fail_to_create_vector_store)
    dependency = api_deps.get_index_pipeline(ingest_settings)
    with pytest.raises(RuntimeError, match="vector store setup failed"):
        next(dependency)

    embedding_client.close.assert_called_once_with()


# ---------------------------------------------------------------------------
# 7. Provider Error Mapping
# ---------------------------------------------------------------------------


def test_ingest_missing_api_key_error(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
    sample_pdf: Path,
):
    mock_pipeline = MagicMock(spec=IndexPipeline)
    mock_pipeline.index_document.side_effect = MissingApiKeyError("No API key")

    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    app.dependency_overrides[get_index_pipeline] = lambda: mock_pipeline
    try:
        client = TestClient(app)
        with sample_pdf.open("rb") as f:
            response = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {admin_token}"},
                data={"subject": "Soft Computing", "doc_type": "notes"},
                files={"file": ("database_notes.pdf", f, "application/pdf")},
            )
        assert response.status_code == 503
        assert "Gemini API key is not configured" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_ingest_rate_limit_error(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
    sample_pdf: Path,
):
    mock_pipeline = MagicMock(spec=IndexPipeline)
    mock_pipeline.index_document.side_effect = RateLimitError("Rate limit exceeded")

    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    app.dependency_overrides[get_index_pipeline] = lambda: mock_pipeline
    try:
        client = TestClient(app)
        with sample_pdf.open("rb") as f:
            response = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {admin_token}"},
                data={"subject": "Soft Computing", "doc_type": "notes"},
                files={"file": ("database_notes.pdf", f, "application/pdf")},
            )
        assert response.status_code == 429
        assert "rate limit exceeded" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_ingest_timeout_error(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
    sample_pdf: Path,
):
    mock_pipeline = MagicMock(spec=IndexPipeline)
    mock_pipeline.index_document.side_effect = EmbeddingTimeoutError("Timed out")

    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    app.dependency_overrides[get_index_pipeline] = lambda: mock_pipeline
    try:
        client = TestClient(app)
        with sample_pdf.open("rb") as f:
            response = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {admin_token}"},
                data={"subject": "Soft Computing", "doc_type": "notes"},
                files={"file": ("database_notes.pdf", f, "application/pdf")},
            )
        assert response.status_code == 504
        assert "timed out" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_ingest_upstream_provider_error(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
    sample_pdf: Path,
):
    mock_pipeline = MagicMock(spec=IndexPipeline)
    mock_pipeline.index_document.side_effect = EmbeddingProviderError("500 internal upstream")

    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    app.dependency_overrides[get_index_pipeline] = lambda: mock_pipeline
    try:
        client = TestClient(app)
        with sample_pdf.open("rb") as f:
            response = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {admin_token}"},
                data={"subject": "Soft Computing", "doc_type": "notes"},
                files={"file": ("database_notes.pdf", f, "application/pdf")},
            )
        assert response.status_code == 502
        assert "provider encountered an error" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 8. Schema Coexistence and Public Endpoints Preservation
# ---------------------------------------------------------------------------


def test_ingest_preserves_auth_schema_and_manifest_coexistence(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
    sample_pdf: Path,
):
    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    try:
        client = TestClient(app)

        # 1. Successful upload
        with sample_pdf.open("rb") as f:
            response = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {admin_token}"},
                data={"subject": "Soft Computing", "doc_type": "notes"},
                files={"file": ("database_notes.pdf", f, "application/pdf")},
            )
        assert response.status_code == 200

        # 2. Verify auth store still functions normally on same database
        user_store = UserStore(ingest_settings.sqlite_path)
        admin_user = user_store.get_user("admin_user")
        assert admin_user is not None
        assert admin_user.role == UserRole.ADMIN
        user_store.close()

        # 3. Verify public endpoints remain public
        assert client.get("/subjects").status_code == 200
        assert client.get("/health").status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_ingest_rejects_control_and_bidi_characters_in_filename(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
    sample_pdf: Path,
):
    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    try:
        client = TestClient(app)
        with sample_pdf.open("rb") as f:
            resp = client.post(
                "/ingest",
                headers={"Authorization": f"Bearer {admin_token}"},
                data={"subject": "Soft Computing", "doc_type": "notes"},
                files={"file": ("notes\u202efd.pdf", f, "application/pdf")},
            )
        assert resp.status_code == 400
        assert "invalid characters" in resp.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_concurrent_ingest_requests_with_real_qdrant_succeed(
    ingest_settings: Settings,
    test_stores,
    admin_token: str,
    pdf_factory,
):
    from concurrent.futures import ThreadPoolExecutor

    pdfs = [
        pdf_factory([f"Unit 1: Topic {idx}\nConcurrent note content {idx}."], name=f"c{idx}.pdf")
        for idx in range(4)
    ]
    app.dependency_overrides[get_settings] = lambda: ingest_settings
    app.dependency_overrides[get_user_store] = lambda: UserStore(ingest_settings.sqlite_path)
    try:
        client = TestClient(app)

        def _upload(idx: int) -> int:
            with pdfs[idx].open("rb") as stream:
                resp = client.post(
                    "/ingest",
                    headers={"Authorization": f"Bearer {admin_token}"},
                    data={"subject": "Soft Computing", "doc_type": "notes", "unit": "1"},
                    files={"file": (f"c{idx}.pdf", stream, "application/pdf")},
                )
            return resp.status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(_upload, range(4)))
        assert statuses == [200] * 4
    finally:
        app.dependency_overrides.clear()

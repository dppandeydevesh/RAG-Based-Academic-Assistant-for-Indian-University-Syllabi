from app.api.deps import get_settings
from app.auth.hasher import hash_password
from app.auth.models import UserRole
from app.auth.store import UserStore
from app.config import Settings
from app.main import app
from fastapi.testclient import TestClient


def test_health_reports_liveness():
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["rag_status"] == "configured"


def test_ready_reports_missing_config(tmp_path):
    unready = Settings(
        _env_file=None,
        jwt_secret=None,
        sqlite_path=tmp_path / "app.sqlite3",
        qdrant_path=tmp_path / "missing_qdrant",
    )
    app.dependency_overrides[get_settings] = lambda: unready
    try:
        response = TestClient(app).get("/ready")
        assert response.status_code == 503
        data = response.json()
        assert data["status"] == "not_ready"
        assert data["checks"]["jwt_secret_configured"] is False
    finally:
        app.dependency_overrides.clear()


def test_ready_returns_ok_when_local_dependencies_exist(tmp_path):
    qdrant_dir = tmp_path / "qdrant"
    qdrant_dir.mkdir()
    sqlite_file = tmp_path / "app.sqlite3"
    store = UserStore(sqlite_file)
    store.create_user("student", hash_password("StudentPass123!"), UserRole.STUDENT)
    store.close()
    ready_settings = Settings(
        _env_file=None,
        jwt_secret="test-secret-at-least-32-characters-long-for-jwt-signing",
        sqlite_path=sqlite_file,
        qdrant_path=qdrant_dir,
    )
    app.dependency_overrides[get_settings] = lambda: ready_settings
    try:
        response = TestClient(app).get("/ready")
        assert response.status_code == 200
        assert response.json()["status"] == "ready"
    finally:
        app.dependency_overrides.clear()


def test_ingestion_is_not_exposed_without_auth():
    assert TestClient(app).post("/ingest").status_code == 401

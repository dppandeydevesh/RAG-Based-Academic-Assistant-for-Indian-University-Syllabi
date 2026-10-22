from fastapi.testclient import TestClient

from app.main import app


def test_health_does_not_claim_rag_is_ready():
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json()["rag_status"] == "not_implemented"


def test_ingestion_is_not_exposed_without_auth():
    assert TestClient(app).post("/ingest").status_code == 404


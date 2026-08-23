"""Phase 1 acceptance: the API boots and the health endpoint responds."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_live_returns_ok() -> None:
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "smartcampus-api"
    assert body["version"] == "0.1.0"
    assert "environment" in body


def test_health_is_public() -> None:
    """Health endpoints are intentionally unauthenticated (uptime probes)."""
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
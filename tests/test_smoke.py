"""
Member 4: Automated Smoke Tests.
Run anytime with: pytest -q
"""

from fastapi.testclient import TestClient

from backend.main import app


def test_health_endpoint() -> None:
    client = TestClient(app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ready"
    assert "model" in data

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_health_endpoint_reports_30_beds():
    response = client.get("/api/v1/health")

    assert response.status_code == 200

    data = response.json()
    assert data["total_beds"] == 30
    assert data["departments"] == {
        "ER": 10,
        "ICU": 8,
        "GW": 12,
    }

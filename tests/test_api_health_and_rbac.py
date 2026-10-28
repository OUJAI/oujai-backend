from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_health_endpoint_reports_30_beds():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["total_beds"] == 30
    assert data["departments"] == {"ER": 10, "ICU": 8, "GW": 12}

def test_telemetry_ingest_preserves_cleaning_state():
    # Nurse transitions ER-02 to CLEANING
    r1 = client.patch(
        "/api/v1/beds/ER-02/state",
        json={"target_state": "CLEANING", "actor_role": "Nurse"},
    )
    assert r1.status_code == 200
    assert r1.json()["operational_state"] == "CLEANING"

    # Sensor publishes occupied signal while ER-02 is CLEANING
    r2 = client.post(
        "/api/v1/telemetry/ingest",
        json={
            "event_id": "evt-syn-100",
            "timestamp_utc": "2026-10-28T12:00:00Z",
            "department": "ER",
            "bed_id": "ER-02",
            "pressure_kpa": 5.1,
            "occupied_signal": True,
        },
    )
    assert r2.status_code == 200
    body = r2.json()
    assert body["operational_state_after"] == "CLEANING"
    assert body["state_overwritten"] is False
    assert body["alert_severity"] == "CRITICAL"

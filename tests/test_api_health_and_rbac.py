from fastapi.testclient import TestClient

from app.main import app, BEDS_STORE
from app.models.domain import OperationalBedState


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


def test_telemetry_ingest_preserves_cleaning_state():
    bed = BEDS_STORE["ER-02"]
    previous_state = bed.operational_state

    bed.operational_state = OperationalBedState.CLEANING

    try:
        response = client.post(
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

        assert response.status_code == 200

        body = response.json()
        assert body["operational_state_after"] == "CLEANING"
        assert body["state_overwritten"] is False
        assert body["alert_severity"] == "CRITICAL"

    finally:
        bed.operational_state = previous_state

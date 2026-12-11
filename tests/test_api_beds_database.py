import pytest
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.session import get_db
from app.core.security import get_current_user
from app.db.seed import seed_beds
from app.main import app
from app.models import db_models  # noqa: F401
from app.models.db_models import Bed, BedStateTransition, OperationalAlert, SyntheticEpisode, TelemetryEvent, User


TEST_ACTOR = None


@pytest.fixture
def database_client():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(engine)

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )

    global TEST_ACTOR
    TEST_ACTOR = User(
        id=uuid4(),
        username="test-nurse",
        password_hash="test-hash",
        role="NURSE",
        assigned_department="ER",
        is_active=True,
    )
    with TestingSessionLocal() as db:
        db.add(TEST_ACTOR)
        seed_beds(db)

    def override_get_db():
        with TestingSessionLocal() as db:
            yield db

    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: TEST_ACTOR

    try:
        with TestClient(app) as client:
            yield client, TestingSessionLocal
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
        TEST_ACTOR = None
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_get_beds_returns_only_the_assigned_department(database_client):
    client, _ = database_client

    response = client.get("/api/v1/beds")

    assert response.status_code == 200

    beds = response.json()
    assert len(beds) == 10
    assert {bed["department"] for bed in beds} == {"ER"}

    bed = next(item for item in beds if item["bed_id"] == "ER-01")
    assert bed["operational_state"] == "AVAILABLE"
    assert bed["sensor_state"] == "EMPTY_SIGNAL"
    assert bed["pos_x"] == 2.0
    assert bed["pos_y"] == 0.0
    assert bed["pos_z"] == 2.0


def test_get_beds_reflects_persisted_database_changes(database_client):
    client, session_factory = database_client

    with session_factory() as db:
        bed = db.get(Bed, "ER-01")
        bed.operational_state = "CLEANING"
        db.commit()

    response = client.get("/api/v1/beds")
    assert response.status_code == 200

    bed = next(
        item for item in response.json()
        if item["bed_id"] == "ER-01"
    )

    assert bed["operational_state"] == "CLEANING"


def test_patch_bed_state_persists_database_change_and_audit_record(database_client):
    client, session_factory = database_client

    response = client.patch(
        "/api/v1/beds/ER-01/state",
        json={
            "target_state": "CLEANING",
        },
    )

    assert response.status_code == 200
    assert response.json()["operational_state"] == "CLEANING"

    with session_factory() as db:
        bed = db.get(Bed, "ER-01")
        assert bed.operational_state == "CLEANING"

        transition = db.query(BedStateTransition).filter_by(
            bed_id="ER-01"
        ).one()

        assert transition.from_state == "AVAILABLE"
        assert transition.to_state == "CLEANING"
        assert transition.trigger_source == "STAFF_API"
        assert transition.actor_user_id == TEST_ACTOR.id


def test_patch_bed_state_rejects_unauthorized_roles(database_client):
    client, session_factory = database_client

    for role in ["VIEWER", "DOCTOR"]:
        TEST_ACTOR.role = role
        response = client.patch(
            "/api/v1/beds/ER-01/state",
            json={
                "target_state": "CLEANING",
            },
        )

        assert response.status_code == 403

    with session_factory() as db:
        bed = db.get(Bed, "ER-01")
        assert bed.operational_state == "AVAILABLE"

        transitions = db.query(BedStateTransition).filter_by(
            bed_id="ER-01"
        ).count()

        assert transitions == 0


def test_department_user_cannot_read_or_change_another_department(database_client):
    client, session_factory = database_client

    beds_response = client.get("/api/v1/beds")
    assert beds_response.status_code == 200
    assert {bed["department"] for bed in beds_response.json()} == {"ER"}

    response = client.patch(
        "/api/v1/beds/ICU-01/state",
        json={"target_state": "CLEANING"},
    )
    assert response.status_code == 404

    with session_factory() as db:
        bed = db.get(Bed, "ICU-01")
        assert bed.operational_state == "AVAILABLE"
        assert db.query(BedStateTransition).filter_by(bed_id="ICU-01").count() == 0


def test_non_admin_without_valid_department_is_denied(database_client):
    client, _ = database_client
    TEST_ACTOR.assigned_department = None

    assert client.get("/api/v1/beds").status_code == 403
    assert client.patch(
        "/api/v1/beds/ER-01/state",
        json={"target_state": "CLEANING"},
    ).status_code == 403

    TEST_ACTOR.assigned_department = "INVALID"
    assert client.get("/api/v1/beds").status_code == 403


def test_admin_has_hospital_wide_bed_access(database_client):
    client, session_factory = database_client
    TEST_ACTOR.role = "ADMIN"
    TEST_ACTOR.assigned_department = None

    response = client.get("/api/v1/beds")
    assert response.status_code == 200
    assert len(response.json()) == 30
    assert {bed["department"] for bed in response.json()} == {"ER", "ICU", "GW"}

    update = client.patch(
        "/api/v1/beds/ICU-01/state",
        json={"target_state": "CLEANING"},
    )
    assert update.status_code == 200
    assert update.json()["operational_state"] == "CLEANING"

    with session_factory() as db:
        bed = db.get(Bed, "ICU-01")
        assert bed.operational_state == "CLEANING"
        transition = db.query(BedStateTransition).filter_by(bed_id="ICU-01").one()
        assert transition.actor_user_id == TEST_ACTOR.id


def test_patch_bed_state_returns_404_for_unknown_bed(database_client):
    client, _ = database_client

    response = client.patch(
        "/api/v1/beds/UNKNOWN-99/state",
        json={
            "target_state": "CLEANING",
        },
    )

    assert response.status_code == 404


def test_occupied_transition_requires_existing_synthetic_episode(database_client):
    client, session_factory = database_client

    missing_episode_response = client.patch(
        "/api/v1/beds/ER-01/state",
        json={
            "target_state": "OCCUPIED",
            "episode_id": "EPI-MISSING",
        },
    )

    assert missing_episode_response.status_code == 400

    with session_factory() as db:
        db.add(
            SyntheticEpisode(
                episode_id="EPI-TEST-001",
                synthetic_patient_code="SYN-PAT-001",
                age_bracket="18-25",
                acuity_level=3,
            )
        )
        db.commit()

    response = client.patch(
        "/api/v1/beds/ER-01/state",
        json={
            "target_state": "OCCUPIED",
            "episode_id": "EPI-TEST-001",
        },
    )

    assert response.status_code == 200
    assert response.json()["operational_state"] == "OCCUPIED"
    assert response.json()["active_episode_id"] == "EPI-TEST-001"

    with session_factory() as db:
        bed = db.get(Bed, "ER-01")
        assert bed.operational_state == "OCCUPIED"
        assert bed.active_episode_id == "EPI-TEST-001"

        transition = db.query(BedStateTransition).filter_by(
            bed_id="ER-01"
        ).one()

        assert transition.episode_id == "EPI-TEST-001"
        assert transition.from_state == "AVAILABLE"
        assert transition.to_state == "OCCUPIED"


def test_transition_preserves_previous_episode_in_audit_history(database_client):
    client, session_factory = database_client

    with session_factory() as db:
        db.add(
            SyntheticEpisode(
                episode_id="EPI-AUDIT-001",
                synthetic_patient_code="SYN-AUDIT-001",
                age_bracket="18-25",
                acuity_level=3,
            )
        )
        db.commit()

    occupied_response = client.patch(
        "/api/v1/beds/ER-01/state",
        json={
            "target_state": "OCCUPIED",
            "episode_id": "EPI-AUDIT-001",
        },
    )
    assert occupied_response.status_code == 200

    cleaning_response = client.patch(
        "/api/v1/beds/ER-01/state",
        json={
            "target_state": "CLEANING",
        },
    )
    assert cleaning_response.status_code == 200
    assert cleaning_response.json()["active_episode_id"] is None

    with session_factory() as db:
        transitions = (
            db.query(BedStateTransition)
            .filter_by(bed_id="ER-01")
            .order_by(BedStateTransition.id)
            .all()
        )

        assert len(transitions) == 2

        assert transitions[0].from_state == "AVAILABLE"
        assert transitions[0].to_state == "OCCUPIED"
        assert transitions[0].episode_id == "EPI-AUDIT-001"

        assert transitions[1].from_state == "OCCUPIED"
        assert transitions[1].to_state == "CLEANING"
        assert transitions[1].episode_id == "EPI-AUDIT-001"


def test_legacy_telemetry_endpoint_is_disabled(database_client):
    client, _ = database_client
    response = client.post("/api/v1/telemetry/ingest", json={})
    assert response.status_code == 410


def test_mqtt_telemetry_topic_persists_event_in_database(database_client):
    import json

    from app.services.mqtt_subscriber import process_mqtt_message

    _, session_factory = database_client

    payload = {
        "schema_version": "1.0",
        "event_id": "evt-syn-mqtt-test-001",
        "timestamp_utc": "2026-10-30T13:00:00Z",
        "department": "ER",
        "bed_id": "ER-01",
        "pressure_kpa": 4.8,
        "occupied_signal": True,
        "sensor_health": "OK",
        "battery_pct": 96,
        "is_synthetic": True,
    }

    result = process_mqtt_message(
        topic="oujai/v1/beds/ER/ER-01/telemetry",
        payload=json.dumps(payload).encode("utf-8"),
        session_factory=session_factory,
    )

    assert result["message_type"] == "telemetry"
    assert result["bed_id"] == "ER-01"

    with session_factory() as db:
        event = db.query(TelemetryEvent).filter_by(
            event_id="evt-syn-mqtt-test-001"
        ).one()

        assert event.bed_id == "ER-01"
        assert event.pressure_kpa == 4.8


def test_mqtt_rejects_topic_payload_bed_mismatch(database_client):
    import json
    from app.services.mqtt_subscriber import process_mqtt_message

    _, session_factory = database_client

    payload = {
        "schema_version": "1.0",
        "event_id": "evt-syn-mqtt-test-002",
        "timestamp_utc": "2026-10-30T13:05:00Z",
        "department": "ER",
        "bed_id": "ER-01",
        "pressure_kpa": 4.0,
        "occupied_signal": True,
        "sensor_health": "OK",
        "battery_pct": 95,
        "is_synthetic": True,
    }

    with pytest.raises(ValueError, match="does not match"):
        process_mqtt_message(
            topic="oujai/v1/beds/ER/ER-02/telemetry",
            payload=json.dumps(payload).encode("utf-8"),
            session_factory=session_factory,
        )

    with session_factory() as db:
        assert db.query(TelemetryEvent).filter_by(
            event_id="evt-syn-mqtt-test-002"
        ).count() == 0


def test_mqtt_rejects_invalid_topic(database_client):
    from app.services.mqtt_subscriber import process_mqtt_message

    _, session_factory = database_client

    with pytest.raises(ValueError, match="Unsupported MQTT topic"):
        process_mqtt_message(
            topic="oujai/v1/invalid/topic",
            payload=b"{}",
            session_factory=session_factory,
        )


def test_mqtt_processes_simulator_heartbeat():
    import json
    from app.services.mqtt_subscriber import process_mqtt_message

    heartbeat = {
        "schema_version": "1.0",
        "timestamp_utc": "2026-10-30T13:10:00Z",
        "active_beds": 30,
        "simulation_speed_multiplier": 1.0,
        "seed": 2026,
    }

    result = process_mqtt_message(
        topic="oujai/v1/sim/status",
        payload=json.dumps(heartbeat).encode("utf-8"),
    )

    assert result["message_type"] == "heartbeat"
    assert result["active_beds"] == 30
    assert result["seed"] == 2026

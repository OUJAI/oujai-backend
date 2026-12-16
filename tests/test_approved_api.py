from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.approved_security import hash_approved_password
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.approved_models import (
    AppUserRecord,
    AuditLogRecord,
    BedAssignmentRecord,
    BedRecordModel,
    BedReservationRecord,
    BedStatusHistoryRecord,
    DepartmentRecord,
    PatientRecord,
    RoleRecord,
    RoomRecord,
    VisitRecord,
)


@pytest.fixture
def approved_api_client():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    with session_factory() as db:
        roles = {
            name: RoleRecord(name=name)
            for name in ("ADMIN", "ER_OPERATOR", "ICU_OPERATOR", "GW_OPERATOR")
        }
        db.add_all(roles.values())
        db.flush()

        for code in ("ER", "ICU", "GW"):
            department = DepartmentRecord(name=f"Synthetic {code}", code=code)
            db.add(department)
            db.flush()
            room = RoomRecord(
                department_id=department.department_id,
                room_number=f"SYN-{code}-01",
                floor=0,
                type="Synthetic Operations Unit",
            )
            db.add(room)
            db.flush()
            for number in range(1, 3):
                db.add(
                    BedRecordModel(
                        room_id=room.room_id,
                        bed_number=f"{code}-{number:02d}",
                        status="Available",
                    )
                )

        patient = PatientRecord(display_code="SYN-PATIENT-001")
        db.add(patient)
        db.flush()
        db.add(VisitRecord(
            patient_id=patient.patient_id,
            admission_time=datetime.now(timezone.utc),
            status="Admitted",
        ))

        for code, role_name in (
            ("er", "ER_OPERATOR"),
            ("icu", "ICU_OPERATOR"),
            ("admin", "ADMIN"),
        ):
            db.add(
                AppUserRecord(
                    role_id=roles[role_name].role_id,
                    name=f"Test {code}",
                    email=f"{code}@oujai.test",
                    password_hash=hash_approved_password("Approved-Test-Password-123"),
                    is_active=True,
                )
            )
        db.commit()

    def override_get_db():
        with session_factory() as db:
            yield db

    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            client.db_session_factory = session_factory
            yield client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
        Base.metadata.drop_all(engine)
        engine.dispose()


def _login(client, email):
    response = client.post(
        "/api/v1/approved/auth/token",
        json={"email": email, "password": "Approved-Test-Password-123"},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def _headers(client, email="er@oujai.test"):
    return {"Authorization": f"Bearer {_login(client, email)}"}


def test_approved_auth_uses_integer_user_id_and_database_role(approved_api_client):
    token = _login(approved_api_client, "icu@oujai.test")
    response = approved_api_client.get(
        "/api/v1/approved/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    profile = response.json()
    assert isinstance(profile["user_id"], int)
    assert profile["role"] == "ICU_OPERATOR"
    assert profile["department_scope"] == "ICU"
    assert "beds:read" in profile["permissions"]
    assert "password_hash" not in profile


def test_approved_bed_inventory_is_department_scoped(approved_api_client):
    response = approved_api_client.get(
        "/api/v1/approved/beds", headers=_headers(approved_api_client)
    )
    assert response.status_code == 200
    beds = response.json()
    assert len(beds) == 2
    assert {bed["department_code"] for bed in beds} == {"ER"}
    assert all(isinstance(bed["bed_id"], int) for bed in beds)
    assert {bed["bed_code"] for bed in beds} == {"ER-01", "ER-02"}
    assert all("sensor_state" not in bed and "pos_x" not in bed for bed in beds)


def test_approved_admin_can_read_all_departments(approved_api_client):
    response = approved_api_client.get(
        "/api/v1/approved/beds", headers=_headers(approved_api_client, "admin@oujai.test")
    )
    assert response.status_code == 200
    assert len(response.json()) == 6
    assert {bed["department_code"] for bed in response.json()} == {"ER", "ICU", "GW"}


def test_approved_routes_reject_missing_or_legacy_token(approved_api_client):
    assert approved_api_client.get("/api/v1/approved/beds").status_code == 401
    from jose import jwt
    from app.core.config import settings

    legacy_style = jwt.encode({"sub": "1"}, settings.jwt_secret_key, algorithm="HS256")
    response = approved_api_client.get(
        "/api/v1/approved/beds",
        headers={"Authorization": f"Bearer {legacy_style}"},
    )
    assert response.status_code == 401


def test_approved_login_rejects_invalid_password(approved_api_client):
    response = approved_api_client.post(
        "/api/v1/approved/auth/token",
        json={"email": "er@oujai.test", "password": "wrong-password"},
    )
    assert response.status_code == 401


def test_approved_lifecycle_reservation_occupancy_and_discharge_are_atomic(approved_api_client):
    headers = _headers(approved_api_client)
    reserve = approved_api_client.post(
        "/api/v1/approved/beds/1/transition",
        headers=headers,
        json={"target_status": "Reserved", "visit_id": 1},
    )
    assert reserve.status_code == 200, reserve.text
    assert reserve.json()["status"] == "Reserved"

    occupy = approved_api_client.post(
        "/api/v1/approved/beds/1/transition",
        headers=headers,
        json={"target_status": "Occupied", "visit_id": 1},
    )
    assert occupy.status_code == 200, occupy.text
    assert occupy.json()["status"] == "Occupied"

    release = approved_api_client.post(
        "/api/v1/approved/beds/1/transition",
        headers=headers,
        json={
            "target_status": "CLEANING",
            "visit_id": 1,
            "visit_outcome": "Discharged",
        },
    )
    assert release.status_code == 200, release.text
    assert release.json()["status"] == "CLEANING"

    with approved_api_client.db_session_factory() as db:
        bed = db.get(BedRecordModel, 1)
        visit = db.get(VisitRecord, 1)
        reservation = db.scalar(select(BedReservationRecord))
        assignment = db.scalar(select(BedAssignmentRecord))
        assert bed.status == "CLEANING"
        assert visit.status == "Discharged"
        assert visit.discharge_time is not None
        assert reservation.status == "Fulfilled"
        assert assignment.end_time is not None
        assert db.scalar(select(func.count()).select_from(BedStatusHistoryRecord)) == 3
        assert db.scalar(select(func.count()).select_from(AuditLogRecord)) == 3


def test_approved_lifecycle_rejects_occupancy_without_visit(approved_api_client):
    response = approved_api_client.post(
        "/api/v1/approved/beds/1/transition",
        headers=_headers(approved_api_client),
        json={"target_status": "Occupied"},
    )
    assert response.status_code == 422
    with approved_api_client.db_session_factory() as db:
        assert db.get(BedRecordModel, 1).status == "Available"
        assert db.scalar(select(func.count()).select_from(BedStatusHistoryRecord)) == 0
        assert db.scalar(select(func.count()).select_from(AuditLogRecord)) == 0


def test_approved_lifecycle_enforces_department_scope(approved_api_client):
    response = approved_api_client.post(
        "/api/v1/approved/beds/3/transition",
        headers=_headers(approved_api_client),
        json={"target_status": "MAINTENANCE"},
    )
    assert response.status_code == 403


def test_approved_reserved_to_available_cancels_reservation(approved_api_client):
    headers = _headers(approved_api_client)
    reserve = approved_api_client.post(
        "/api/v1/approved/beds/1/transition",
        headers=headers,
        json={"target_status": "Reserved", "visit_id": 1},
    )
    assert reserve.status_code == 200
    cancel = approved_api_client.post(
        "/api/v1/approved/beds/1/transition",
        headers=headers,
        json={"target_status": "Available", "visit_id": 1},
    )
    assert cancel.status_code == 200, cancel.text
    with approved_api_client.db_session_factory() as db:
        reservation = db.scalar(select(BedReservationRecord))
        assert reservation.status == "Cancelled"
        assert db.get(BedRecordModel, 1).status == "Available"

def test_approved_health_reports_database_and_department_inventory(approved_api_client):
    response = approved_api_client.get("/api/v1/approved/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload == {
        "status": "healthy",
        "service": "oujai-backend-approved",
        "database": "connected",
        "total_beds": 6,
        "departments": {"ER": 2, "ICU": 2, "GW": 2},
    }


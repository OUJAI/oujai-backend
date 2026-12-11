from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.core.security as security
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db
from app.db.seed import seed_beds
from app.main import app
from app.models.db_models import User
from app.models import db_models  # noqa: F401


@pytest.fixture
def auth_client(monkeypatch):
    monkeypatch.setattr(security, "JWT_SECRET_KEY", "test-secret-that-is-long-enough-for-hmac-sha256")
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    with session_factory() as db:
        db.add(
            User(
                id=uuid4(),
                username="nurse.test",
                password_hash=hash_password("test-password-123"),
                role="NURSE",
                assigned_department="ER",
                is_active=True,
            )
        )
        db.commit()
        seed_beds(db)

    def override_get_db():
        with session_factory() as db:
            yield db

    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_login_issues_token_and_token_reads_assigned_department_beds(auth_client):
    login = auth_client.post(
        "/api/v1/auth/token",
        json={"username": "nurse.test", "password": "test-password-123"},
    )
    assert login.status_code == 200
    payload = login.json()
    assert payload["token_type"] == "bearer"
    assert payload["role"] == "Nurse"

    response = auth_client.get(
        "/api/v1/beds",
        headers={"Authorization": f"Bearer {payload['access_token']}"},
    )
    assert response.status_code == 200
    beds = response.json()
    assert len(beds) == 10
    assert {bed["department"] for bed in beds} == {"ER"}


def test_invalid_login_is_rejected(auth_client):
    response = auth_client.post(
        "/api/v1/auth/token",
        json={"username": "nurse.test", "password": "wrong-password"},
    )
    assert response.status_code == 401


def test_client_cannot_supply_actor_role(auth_client):
    login = auth_client.post(
        "/api/v1/auth/token",
        json={"username": "nurse.test", "password": "test-password-123"},
    )
    token = login.json()["access_token"]
    response = auth_client.patch(
        "/api/v1/beds/ER-01/state",
        headers={"Authorization": f"Bearer {token}"},
        json={"target_state": "CLEANING", "actor_role": "ADMIN"},
    )
    assert response.status_code == 422


def test_bed_state_update_uses_database_actor_identity(auth_client):
    login = auth_client.post(
        "/api/v1/auth/token",
        json={"username": "nurse.test", "password": "test-password-123"},
    )
    token = login.json()["access_token"]
    response = auth_client.patch(
        "/api/v1/beds/ER-01/state",
        headers={"Authorization": f"Bearer {token}"},
        json={"target_state": "CLEANING"},
    )
    assert response.status_code == 200
    assert response.json()["operational_state"] == "CLEANING"


def test_authenticated_user_cannot_change_bed_in_another_department(auth_client):
    login = auth_client.post(
        "/api/v1/auth/token",
        json={"username": "nurse.test", "password": "test-password-123"},
    )
    token = login.json()["access_token"]
    response = auth_client.patch(
        "/api/v1/beds/ICU-01/state",
        headers={"Authorization": f"Bearer {token}"},
        json={"target_state": "CLEANING"},
    )
    assert response.status_code == 404



def test_current_user_profile_returns_server_derived_role_department_and_permissions(auth_client):
    login = auth_client.post(
        "/api/v1/auth/token",
        json={"username": "nurse.test", "password": "test-password-123"},
    )
    token = login.json()["access_token"]

    response = auth_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    profile = response.json()
    assert profile["username"] == "nurse.test"
    assert profile["role"] == "NURSE"
    assert profile["role_label"] == "Nurse"
    assert profile["assigned_department"] == "ER"
    assert profile["permissions"] == [
        "alerts:ack",
        "beds:read",
        "beds:write",
        "forecasts:read",
    ]
    assert "password_hash" not in profile
    assert "access_token" not in profile


def test_current_user_profile_requires_authentication(auth_client):
    response = auth_client.get("/api/v1/auth/me")
    assert response.status_code == 401


def test_current_user_profile_fails_closed_for_invalid_department(auth_client):
    from sqlalchemy import select
    from app.db.session import get_db

    override = app.dependency_overrides[get_db]
    db_generator = override()
    db = next(db_generator)
    user = db.scalar(select(User).where(User.username == "nurse.test"))
    user.assigned_department = "BAD"
    db.commit()
    try:
        login = auth_client.post(
            "/api/v1/auth/token",
            json={"username": "nurse.test", "password": "test-password-123"},
        )
        token = login.json()["access_token"]
        response = auth_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 403
    finally:
        try:
            next(db_generator)
        except StopIteration:
            pass

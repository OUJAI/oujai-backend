import pytest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.session import get_db
from app.db.seed import seed_beds
from app.main import app
from app.models import db_models  # noqa: F401
from app.models.db_models import Bed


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

    with TestingSessionLocal() as db:
        seed_beds(db)

    def override_get_db():
        with TestingSessionLocal() as db:
            yield db

    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client, TestingSessionLocal
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_get_beds_reads_all_30_beds_from_database(database_client):
    client, _ = database_client

    response = client.get("/api/v1/beds")

    assert response.status_code == 200

    beds = response.json()
    assert len(beds) == 30

    departments = {}
    for bed in beds:
        departments[bed["department"]] = (
            departments.get(bed["department"], 0) + 1
        )

    assert departments == {"ER": 10, "ICU": 8, "GW": 12}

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

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.seed import seed_beds
from app.db.session import get_db
from app.main import app
from app.models import db_models  # noqa: F401


@pytest.fixture
def client_with_database():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSessionLocal = sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )
    with TestingSessionLocal() as db:
        seed_beds(db)

    def override_get_db():
        with TestingSessionLocal() as db:
            yield db

    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_health_endpoint_reports_database_backed_30_beds(client_with_database):
    response = client_with_database.get("/api/v1/health")

    assert response.status_code == 200
    data = response.json()
    assert data["database"] == "connected"
    assert data["total_beds"] == 30
    assert data["departments"] == {"ER": 10, "ICU": 8, "GW": 12}


def test_bed_inventory_requires_authentication(client_with_database):
    response = client_with_database.get("/api/v1/beds")
    assert response.status_code == 401

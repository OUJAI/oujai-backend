import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models import db_models  # noqa: F401
from app.models.db_models import Bed
from app.db.seed import seed_beds


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )

    with TestingSession() as session:
        yield session

    Base.metadata.drop_all(engine)
    engine.dispose()


def test_seed_creates_canonical_30_beds(db_session):
    result = seed_beds(db_session)

    assert result == {
        "inserted": 30,
        "skipped": 0,
        "total": 30,
    }

    counts = {
        department: db_session.scalar(
            select(func.count())
            .select_from(Bed)
            .where(Bed.department == department)
        )
        for department in ("ER", "ICU", "GW")
    }

    assert counts == {"ER": 10, "ICU": 8, "GW": 12}

    assert db_session.get(Bed, "ER-01") is not None
    assert db_session.get(Bed, "ICU-08") is not None
    assert db_session.get(Bed, "GW-12") is not None


def test_seed_is_idempotent_and_preserves_existing_state(db_session):
    first = seed_beds(db_session)
    assert first["inserted"] == 30

    bed = db_session.get(Bed, "ER-01")
    bed.operational_state = "CLEANING"
    db_session.commit()

    second = seed_beds(db_session)

    assert second == {
        "inserted": 0,
        "skipped": 30,
        "total": 30,
    }

    preserved_bed = db_session.get(Bed, "ER-01")
    assert preserved_bed.operational_state == "CLEANING"

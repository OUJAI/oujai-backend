from sqlalchemy import create_engine, inspect
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models import db_models  # noqa: F401


def test_all_eight_contract_tables_create_on_sqlite():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    try:
        Base.metadata.create_all(engine)
        inspector = inspect(engine)

        expected_tables = {
            "users",
            "beds",
            "synthetic_episodes",
            "bed_state_transitions",
            "patient_transfers",
            "telemetry_events",
            "operational_alerts",
            "bed_demand_forecasts",
        }

        assert expected_tables.issubset(set(inspector.get_table_names()))

        bed_columns = {
            column["name"] for column in inspector.get_columns("beds")
        }
        assert {
            "bed_id",
            "department",
            "operational_state",
            "last_sensor_state",
            "active_episode_id",
            "pos_x",
            "pos_y",
            "pos_z",
        }.issubset(bed_columns)

        telemetry_unique_constraints = inspector.get_unique_constraints(
            "telemetry_events"
        )
        assert not any(
            "event_id" in constraint.get("column_names", [])
            for constraint in telemetry_unique_constraints
        )

        telemetry_indexes = inspector.get_indexes("telemetry_events")
        assert any(
            "event_id" in index["column_names"] and not index["unique"]
            for index in telemetry_indexes
        )
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()

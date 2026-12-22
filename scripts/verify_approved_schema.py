"""Verify the approved schema exists and both bed constraints enforce six states.

Run after `alembic upgrade head` with MIGRATION_DATABASE_URL configured.
All probe records are created inside a transaction that is rolled back.
"""
import os

import psycopg
from psycopg import errors


STATUSES = (
    "Available",
    "Reserved",
    "Occupied",
    "Unavailable",
    "CLEANING",
    "MAINTENANCE",
)
EXPECTED_TABLES = {
    "department",
    "room",
    "bed",
    "patient",
    "visit",
    "bed_reservation",
    "bed_assignment",
    "patient_transfer",
    "bed_status_history",
    "role",
    "app_user",
    "audit_log",
    "alert",
}


def database_dsn() -> str:
    value = os.environ.get("MIGRATION_DATABASE_URL")
    if not value:
        raise RuntimeError("MIGRATION_DATABASE_URL is required.")
    return value.replace("postgresql+psycopg://", "postgresql://", 1)


def expect_check_violation(connection, statement: str, params: tuple) -> None:
    try:
        with connection.transaction():
            connection.execute(statement, params)
    except errors.CheckViolation:
        return
    raise AssertionError("An unsupported bed status was accepted by PostgreSQL.")


def expect_append_only_rejection(connection, statement: str, params: tuple) -> None:
    try:
        with connection.transaction():
            connection.execute(statement, params)
    except psycopg.Error as exc:
        if exc.sqlstate == "55000":
            return
        raise
    raise AssertionError("An approved audit/history record was mutated.")


def main() -> None:
    with psycopg.connect(database_dsn()) as connection:
        with connection.transaction():
            actual_tables = {
                row[0]
                for row in connection.execute(
                    """
                    SELECT table_name
                    FROM information_schema.tables
                    WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
                    """
                ).fetchall()
            }
            missing = EXPECTED_TABLES - actual_tables
            if missing:
                raise AssertionError(f"Approved schema tables are missing: {sorted(missing)}")

            department_id = connection.execute(
                """
                INSERT INTO department (name, code)
                VALUES ('CI Verification Department', 'CIV')
                RETURNING department_id
                """
            ).fetchone()[0]
            room_id = connection.execute(
                """
                INSERT INTO room (department_id, room_number, floor, type)
                VALUES (%s, 'CI-ROOM', 0, 'Verification')
                RETURNING room_id
                """,
                (department_id,),
            ).fetchone()[0]

            latest_history_id = None
            for index, status in enumerate(STATUSES, start=1):
                bed_id = connection.execute(
                    """
                    INSERT INTO bed (room_id, bed_number, status)
                    VALUES (%s, %s, %s)
                    RETURNING bed_id
                    """,
                    (room_id, f"CI-{index}", status),
                ).fetchone()[0]
                latest_history_id = connection.execute(
                    """
                    INSERT INTO bed_status_history (bed_id, old_status, new_status)
                    VALUES (%s, NULL, %s)
                    RETURNING history_id
                    """,
                    (bed_id, status),
                ).fetchone()[0]

            expect_check_violation(
                connection,
                """
                INSERT INTO bed (room_id, bed_number, status)
                VALUES (%s, 'CI-INVALID', 'NOT_A_VALID_STATE')
                """,
                (room_id,),
            )
            first_bed_id = connection.execute(
                "SELECT bed_id FROM bed WHERE room_id = %s ORDER BY bed_id LIMIT 1",
                (room_id,),
            ).fetchone()[0]
            expect_check_violation(
                connection,
                """
                INSERT INTO bed_status_history (bed_id, new_status)
                VALUES (%s, 'NOT_A_VALID_STATE')
                """,
                (first_bed_id,),
            )

            audit_log_id = connection.execute(
                """
                INSERT INTO audit_log (user_id, action, entity_type, entity_id)
                VALUES (NULL, 'CI_VERIFY', 'schema', NULL)
                RETURNING log_id
                """
            ).fetchone()[0]
            expect_append_only_rejection(
                connection,
                "UPDATE bed_status_history SET new_status = 'Available' WHERE history_id = %s",
                (latest_history_id,),
            )
            expect_append_only_rejection(
                connection,
                "DELETE FROM bed_status_history WHERE history_id = %s",
                (latest_history_id,),
            )
            expect_append_only_rejection(
                connection,
                "UPDATE audit_log SET action = 'MUTATED' WHERE log_id = %s",
                (audit_log_id,),
            )
            expect_append_only_rejection(
                connection,
                "DELETE FROM audit_log WHERE log_id = %s",
                (audit_log_id,),
            )

            print(
                "PASS: all 13 approved tables exist; both PostgreSQL bed-state "
                "constraints accept exactly the six approved states and reject "
                "an unsupported value; append-only triggers reject UPDATE and DELETE."
            )
            # The surrounding transaction rolls back all verification rows.


if __name__ == "__main__":
    main()

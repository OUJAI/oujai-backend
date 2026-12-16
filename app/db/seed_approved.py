"""Idempotently seed the approved synthetic hospital directory and role catalogue.

Run with migration-owner credentials after `alembic upgrade head`.
This seed does not create user accounts or patients and never resets existing
bed statuses. The single room per department is a synthetic grouping only;
floor=0 means unassigned in the synthetic topology, not a real hospital floor.
"""
import psycopg
from psycopg import sql

from app.core.config import resolve_database_url


DEPARTMENTS = (
    ("Emergency Department", "ER", "SYN-ER-01"),
    ("Intensive Care Unit", "ICU", "SYN-ICU-01"),
    ("General Ward", "GW", "SYN-GW-01"),
)
BEDS_PER_DEPARTMENT = {"ER": 10, "ICU": 8, "GW": 12}
ROLES = ("ADMIN", "ER_OPERATOR", "ICU_OPERATOR", "GW_OPERATOR")


def _dsn() -> str:
    url = resolve_database_url("migration")
    if url is None or not url.drivername.startswith("postgresql"):
        raise RuntimeError("A PostgreSQL migration-owner URL is required for approved seeding.")
    return url.render_as_string(hide_password=False).replace(
        "postgresql+psycopg://", "postgresql://", 1
    )


def seed_approved_directory() -> dict[str, int]:
    inserted_beds = 0
    skipped_beds = 0

    with psycopg.connect(_dsn()) as connection:
        with connection.transaction():
            for name, code, room_number in DEPARTMENTS:
                connection.execute(
                    """
                    INSERT INTO department (name, code)
                    VALUES (%s, %s)
                    ON CONFLICT (code) DO NOTHING
                    """,
                    (name, code),
                )
                department = connection.execute(
                    "SELECT department_id, name FROM department WHERE code = %s",
                    (code,),
                ).fetchone()
                if department is None or department[1] != name:
                    raise RuntimeError(f"Department code {code} exists with an unexpected name.")

                department_id = department[0]
                connection.execute(
                    """
                    INSERT INTO room (department_id, room_number, floor, type)
                    VALUES (%s, %s, 0, 'Synthetic Operations Unit')
                    ON CONFLICT (department_id, room_number) DO NOTHING
                    """,
                    (department_id, room_number),
                )
                room = connection.execute(
                    """
                    SELECT room_id, floor, type FROM room
                    WHERE department_id = %s AND room_number = %s
                    """,
                    (department_id, room_number),
                ).fetchone()
                if room is None or room[1] != 0 or room[2] != "Synthetic Operations Unit":
                    raise RuntimeError(f"Synthetic room {room_number} conflicts with existing data.")

                room_id = room[0]
                for number in range(1, BEDS_PER_DEPARTMENT[code] + 1):
                    bed_number = f"{code}-{number:02d}"
                    result = connection.execute(
                        """
                        INSERT INTO bed (room_id, bed_number, status)
                        VALUES (%s, %s, 'Available')
                        ON CONFLICT (room_id, bed_number) DO NOTHING
                        RETURNING bed_id
                        """,
                        (room_id, bed_number),
                    ).fetchone()
                    if result is None:
                        skipped_beds += 1
                    else:
                        inserted_beds += 1

            for role_name in ROLES:
                connection.execute(
                    "INSERT INTO role (name) VALUES (%s) ON CONFLICT (name) DO NOTHING",
                    (role_name,),
                )

            counts = dict(
                connection.execute(
                    """
                    SELECT d.code, count(b.bed_id)
                    FROM department AS d
                    LEFT JOIN room AS r ON r.department_id = d.department_id
                    LEFT JOIN bed AS b ON b.room_id = r.room_id
                    WHERE d.code IN ('ER', 'ICU', 'GW')
                    GROUP BY d.code
                    """
                ).fetchall()
            )
            normalized_counts = {code: int(counts.get(code, 0)) for code in BEDS_PER_DEPARTMENT}
            total = sum(normalized_counts.values())
            if normalized_counts != BEDS_PER_DEPARTMENT or total != 30:
                raise RuntimeError(
                    f"Approved inventory mismatch: {normalized_counts}; total={total}."
                )

            role_count = connection.execute(
                "SELECT count(*) FROM role WHERE name = ANY(%s)",
                (list(ROLES),),
            ).fetchone()[0]
            if role_count != len(ROLES):
                raise RuntimeError("Approved role catalogue is incomplete.")

    return {
        "inserted_beds": inserted_beds,
        "skipped_existing_beds": skipped_beds,
        "total_beds": 30,
        "ER": 10,
        "ICU": 8,
        "GW": 12,
        "roles": len(ROLES),
    }


def main() -> None:
    result = seed_approved_directory()
    print("Approved synthetic directory seed completed.")
    for key, value in result.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()

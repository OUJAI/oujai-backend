"""Exercise the approved lifecycle service against PostgreSQL as the restricted app role."""
import os
import uuid

import psycopg
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.contracts.approved_schema import BedStatus, VisitStatus
from app.core.approved_security import ApprovedPrincipal, hash_approved_password
from app.models.approved_models import (
    AuditLogRecord,
    BedAssignmentRecord,
    BedRecordModel,
    BedReservationRecord,
    BedStatusHistoryRecord,
    VisitRecord,
)
from app.services.approved_bed_lifecycle import transition_approved_bed


def _dsn(name: str) -> str:
    value = os.environ[name]
    return value.replace("postgresql+psycopg://", "postgresql://", 1)


def main() -> None:
    email = f"ci-lifecycle-{uuid.uuid4().hex[:12]}@oujai.test"
    display_code = f"SYN-CI-{uuid.uuid4().hex[:12]}"

    with psycopg.connect(_dsn("MIGRATION_DATABASE_URL")) as owner:
        role_id = owner.execute(
            "SELECT role_id FROM role WHERE name = 'ER_OPERATOR'"
        ).fetchone()[0]
        patient_id = owner.execute(
            "INSERT INTO patient (display_code) VALUES (%s) RETURNING patient_id",
            (display_code,),
        ).fetchone()[0]
        visit_id = owner.execute(
            """
            INSERT INTO visit (patient_id, admission_time, status)
            VALUES (%s, now(), 'Admitted')
            RETURNING visit_id
            """,
            (patient_id,),
        ).fetchone()[0]
        user_id = owner.execute(
            """
            INSERT INTO app_user (role_id, name, email, password_hash, is_active)
            VALUES (%s, 'CI Lifecycle Actor', %s, %s, TRUE)
            RETURNING user_id
            """,
            (role_id, email, hash_approved_password("CI-Approved-Lifecycle-Password-123")),
        ).fetchone()[0]
        bed_id = owner.execute(
            """
            SELECT b.bed_id
            FROM bed b
            JOIN room r ON r.room_id = b.room_id
            JOIN department d ON d.department_id = r.department_id
            WHERE d.code = 'ER' AND b.status = 'Available'
            ORDER BY b.bed_id
            LIMIT 1
            """
        ).fetchone()[0]

    actor = ApprovedPrincipal(
        user_id=user_id,
        name="CI Lifecycle Actor",
        email=email,
        role_name="ER_OPERATOR",
        department_scope="ER",
        is_active=True,
    )
    engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
    try:
        with Session(engine, autoflush=False, expire_on_commit=False) as db:
            transition_approved_bed(
                db, bed_id, BedStatus.RESERVED, actor, visit_id=visit_id
            )
            transition_approved_bed(
                db, bed_id, BedStatus.OCCUPIED, actor, visit_id=visit_id
            )
            transition_approved_bed(
                db, bed_id, BedStatus.CLEANING, actor,
                visit_id=visit_id, visit_outcome=VisitStatus.DISCHARGED,
            )

            assert db.get(BedRecordModel, bed_id).status == BedStatus.CLEANING.value
            assert db.get(VisitRecord, visit_id).status == VisitStatus.DISCHARGED.value
            reservation = db.scalar(
                select(BedReservationRecord).where(
                    BedReservationRecord.bed_id == bed_id,
                    BedReservationRecord.visit_id == visit_id,
                )
            )
            assignment = db.scalar(
                select(BedAssignmentRecord).where(
                    BedAssignmentRecord.bed_id == bed_id,
                    BedAssignmentRecord.visit_id == visit_id,
                )
            )
            assert reservation.status == "Fulfilled"
            assert assignment.end_time is not None
            assert db.scalar(
                select(func.count()).select_from(BedStatusHistoryRecord).where(
                    BedStatusHistoryRecord.bed_id == bed_id
                )
            ) == 3
            assert db.scalar(
                select(func.count()).select_from(AuditLogRecord).where(
                    AuditLogRecord.entity_type == "bed",
                    AuditLogRecord.entity_id == bed_id,
                    AuditLogRecord.user_id == user_id,
                )
            ) == 3

            try:
                transition_approved_bed(
                    db, bed_id, BedStatus.OCCUPIED, actor, visit_id=visit_id
                )
            except Exception:
                pass
            else:
                raise AssertionError("Illegal CLEANING -> Occupied transition was accepted.")

            assert db.get(BedRecordModel, bed_id).status == BedStatus.CLEANING.value
            assert db.scalar(
                select(func.count()).select_from(BedStatusHistoryRecord).where(
                    BedStatusHistoryRecord.bed_id == bed_id
                )
            ) == 3
    finally:
        engine.dispose()

    print("PASS: restricted PostgreSQL runtime role completed reserve -> occupy -> discharge/cleaning.")
    print("PASS: bed assignment, reservation, visit, status history, and audit were committed atomically.")


if __name__ == "__main__":
    main()

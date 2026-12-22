"""Transactional bed lifecycle for the approved 13-table schema.

All state changes are policy checked, department scoped, serialized on the bed
and visit rows, and committed with their history/audit records as one unit.
"""
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts.approved_schema import BedStatus, VisitStatus, ReservationStatus, TransferStatus
from app.core.approved_security import ApprovedPrincipal
from app.models.approved_models import (
    AuditLogRecord,
    BedAssignmentRecord,
    BedRecordModel,
    BedReservationRecord,
    BedStatusHistoryRecord,
    DepartmentRecord,
    PatientTransferRecord,
    RoomRecord,
    VisitRecord,
)


ALLOWED_TRANSITIONS: dict[BedStatus, frozenset[BedStatus]] = {
    BedStatus.AVAILABLE: frozenset({
        BedStatus.RESERVED, BedStatus.OCCUPIED, BedStatus.CLEANING,
        BedStatus.MAINTENANCE, BedStatus.UNAVAILABLE,
    }),
    BedStatus.RESERVED: frozenset({BedStatus.OCCUPIED, BedStatus.AVAILABLE}),
    BedStatus.OCCUPIED: frozenset({BedStatus.CLEANING}),
    BedStatus.CLEANING: frozenset({
        BedStatus.AVAILABLE, BedStatus.MAINTENANCE, BedStatus.UNAVAILABLE,
    }),
    BedStatus.MAINTENANCE: frozenset({BedStatus.AVAILABLE, BedStatus.UNAVAILABLE}),
    BedStatus.UNAVAILABLE: frozenset({BedStatus.AVAILABLE, BedStatus.MAINTENANCE}),
}


def _fail(status_code: int, detail: str) -> None:
    raise HTTPException(status_code=status_code, detail=detail)


def transition_approved_bed(
    db: Session,
    bed_id: int,
    target_status: BedStatus,
    actor: ApprovedPrincipal,
    visit_id: int | None = None,
    visit_outcome: VisitStatus | None = None,
) -> dict:
    """Apply one approved transition and its dependent records atomically."""
    try:
        bed_row = db.execute(
            select(BedRecordModel, DepartmentRecord.code)
            .join(RoomRecord, RoomRecord.room_id == BedRecordModel.room_id)
            .join(DepartmentRecord, DepartmentRecord.department_id == RoomRecord.department_id)
            .where(BedRecordModel.bed_id == bed_id)
            .with_for_update(of=BedRecordModel)
        ).one_or_none()
        if bed_row is None:
            _fail(404, "Bed not found.")
        bed, department_code = bed_row
        if actor.department_scope is not None and department_code != actor.department_scope:
            _fail(403, "Bed is outside your department scope.")

        current = BedStatus(bed.status)
        if target_status not in ALLOWED_TRANSITIONS[current]:
            _fail(409, f"Transition {current.value} -> {target_status.value} is not allowed.")

        now = datetime.now(timezone.utc)
        reservation = None
        assignment = None
        visit = None

        if target_status in (BedStatus.RESERVED, BedStatus.OCCUPIED) or current == BedStatus.RESERVED:
            if visit_id is None:
                _fail(422, "visit_id is required for reservation and occupancy transitions.")
            visit = db.scalar(
                select(VisitRecord)
                .where(VisitRecord.visit_id == visit_id)
                .with_for_update()
            )
            if visit is None:
                _fail(404, "Visit not found.")
            if visit.status != VisitStatus.ADMITTED.value:
                _fail(409, "The visit must be Admitted before bed reservation or assignment.")

        if target_status == BedStatus.RESERVED:
            active_reservation = db.scalar(
                select(BedReservationRecord.reservation_id).where(
                    BedReservationRecord.bed_id == bed_id,
                    BedReservationRecord.status == ReservationStatus.RESERVED.value,
                ).limit(1)
            )
            active_visit_reservation = db.scalar(
                select(BedReservationRecord.reservation_id).where(
                    BedReservationRecord.visit_id == visit_id,
                    BedReservationRecord.status == ReservationStatus.RESERVED.value,
                ).limit(1)
            )
            if active_reservation is not None:
                _fail(409, "Bed already has an active reservation.")
            if active_visit_reservation is not None:
                _fail(409, "Visit already has an active bed reservation.")
            active_assignment = db.scalar(
                select(BedAssignmentRecord.assignment_id).where(
                    BedAssignmentRecord.bed_id == bed_id,
                    BedAssignmentRecord.end_time.is_(None),
                ).limit(1)
            )
            if active_assignment is not None:
                _fail(409, "Bed already has an active assignment.")
            reservation = BedReservationRecord(
                visit_id=visit_id, bed_id=bed_id,
                reserved_at=now, status=ReservationStatus.RESERVED.value,
            )
            db.add(reservation)

        elif target_status == BedStatus.OCCUPIED:
            if current == BedStatus.AVAILABLE:
                active_reservation = db.scalar(
                    select(BedReservationRecord.reservation_id).where(
                        BedReservationRecord.bed_id == bed_id,
                        BedReservationRecord.status == ReservationStatus.RESERVED.value,
                    ).limit(1)
                )
                visit_reservation = db.scalar(
                    select(BedReservationRecord.reservation_id).where(
                        BedReservationRecord.visit_id == visit_id,
                        BedReservationRecord.status == ReservationStatus.RESERVED.value,
                    ).limit(1)
                )
                if active_reservation is not None or visit_reservation is not None:
                    _fail(409, "An active reservation exists; occupancy must fulfill that reservation.")
            active_assignment = db.scalar(
                select(BedAssignmentRecord.assignment_id).where(
                    BedAssignmentRecord.bed_id == bed_id,
                    BedAssignmentRecord.end_time.is_(None),
                ).limit(1)
            )
            if active_assignment is not None:
                _fail(409, "Bed already has an active assignment.")
            visit_assignment = db.scalar(
                select(BedAssignmentRecord.assignment_id).where(
                    BedAssignmentRecord.visit_id == visit_id,
                    BedAssignmentRecord.end_time.is_(None),
                ).limit(1)
            )
            if visit_assignment is not None:
                _fail(409, "Visit already has an active bed assignment.")

            if current == BedStatus.RESERVED:
                reservation = db.scalar(
                    select(BedReservationRecord)
                    .where(
                        BedReservationRecord.bed_id == bed_id,
                        BedReservationRecord.visit_id == visit_id,
                        BedReservationRecord.status == ReservationStatus.RESERVED.value,
                    )
                    .with_for_update()
                )
                if reservation is None:
                    _fail(409, "A matching active reservation is required.")
                reservation.status = ReservationStatus.FULFILLED.value
            assignment = BedAssignmentRecord(
                visit_id=visit_id, bed_id=bed_id, start_time=now,
            )
            db.add(assignment)
            visit.status = VisitStatus.IN_BED.value

        elif current == BedStatus.RESERVED and target_status == BedStatus.AVAILABLE:
            reservation = db.scalar(
                select(BedReservationRecord)
                .where(
                    BedReservationRecord.bed_id == bed_id,
                    BedReservationRecord.visit_id == visit_id,
                    BedReservationRecord.status == ReservationStatus.RESERVED.value,
                )
                .with_for_update()
            )
            if reservation is None:
                _fail(409, "A matching active reservation is required to cancel.")
            reservation.status = ReservationStatus.CANCELLED.value

        elif current == BedStatus.OCCUPIED and target_status == BedStatus.CLEANING:
            if visit_id is None:
                _fail(422, "visit_id is required when releasing an occupied bed.")
            if visit_outcome not in (VisitStatus.DISCHARGED, VisitStatus.TRANSFERRED):
                _fail(422, "visit_outcome must be Discharged or Transferred.")
            visit = db.scalar(
                select(VisitRecord)
                .where(VisitRecord.visit_id == visit_id)
                .with_for_update()
            )
            if visit is None or visit.status != VisitStatus.IN_BED.value:
                _fail(409, "An active In-Bed visit is required.")
            assignment = db.scalar(
                select(BedAssignmentRecord)
                .where(
                    BedAssignmentRecord.bed_id == bed_id,
                    BedAssignmentRecord.visit_id == visit_id,
                    BedAssignmentRecord.end_time.is_(None),
                )
                .with_for_update()
            )
            if assignment is None:
                _fail(409, "An active bed assignment is required.")
            if visit_outcome == VisitStatus.TRANSFERRED:
                completed_transfer = db.scalar(
                    select(PatientTransferRecord.transfer_id).where(
                        PatientTransferRecord.visit_id == visit_id,
                        PatientTransferRecord.from_bed_id == bed_id,
                        PatientTransferRecord.status == TransferStatus.COMPLETED.value,
                        PatientTransferRecord.completed_at.is_not(None),
                    ).limit(1)
                )
                if completed_transfer is None:
                    _fail(409, "A completed patient transfer from this bed is required.")
            assignment.end_time = now
            visit.status = visit_outcome.value
            if visit_outcome == VisitStatus.DISCHARGED:
                visit.discharge_time = now

        old_status = bed.status
        bed.status = target_status.value
        db.add(BedStatusHistoryRecord(
            bed_id=bed_id, old_status=old_status,
            new_status=target_status.value, changed_at=now,
        ))
        db.add(AuditLogRecord(
            user_id=actor.user_id,
            action=f"BED_STATUS_CHANGED:{old_status}->{target_status.value}",
            entity_type="bed",
            entity_id=bed_id,
            created_at=now,
        ))
        db.flush()
        result = {
            "bed_id": bed_id,
            "bed_code": bed.bed_number,
            "department_code": department_code,
            "old_status": old_status,
            "status": target_status.value,
            "visit_id": visit_id,
            "changed_at": now.isoformat(),
        }
        db.commit()
        return result
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

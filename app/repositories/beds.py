from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.db_models import Bed, BedStateTransition, SyntheticEpisode
from app.models.domain import (
    BedRecord,
    Department,
    OperationalBedState,
    SensorSignalState,
    UserRole,
)
from app.services.bed_state_machine import update_bed_operational_state


def serialize_bed(bed: Bed) -> dict:
    return {
        "bed_id": bed.bed_id,
        "department": bed.department,
        "operational_state": bed.operational_state,
        "sensor_state": bed.last_sensor_state,
        "active_episode_id": bed.active_episode_id,
        "pos_x": bed.pos_x,
        "pos_y": bed.pos_y,
        "pos_z": bed.pos_z,
    }


def list_beds(db: Session, department: str | None = None) -> list[dict]:
    statement = select(Bed)
    if department is not None:
        statement = statement.where(Bed.department == department)
    beds = db.scalars(statement.order_by(Bed.bed_id)).all()
    return [serialize_bed(bed) for bed in beds]


def transition_bed_state(
    db: Session,
    bed_id: str,
    target_state: OperationalBedState,
    actor_role: UserRole,
    episode_id: str | None = None,
    actor_user_id: UUID | None = None,
    allowed_department: str | None = None,
) -> dict:
    try:
        # PostgreSQL row-level locking serializes competing requests for this bed.
        bed = db.scalar(
            select(Bed).where(Bed.bed_id == bed_id).with_for_update()
        )
        if bed is None or (
            allowed_department is not None and bed.department != allowed_department
        ):
            # Do not reveal whether a bed exists outside the caller's department.
            raise LookupError(f"Bed {bed_id} not found")

        if (
            target_state == OperationalBedState.OCCUPIED
            and episode_id
            and db.get(SyntheticEpisode, episode_id) is None
        ):
            raise ValueError(f"Synthetic episode {episode_id} does not exist.")

        domain_bed = BedRecord(
            bed_id=bed.bed_id,
            department=Department(bed.department),
            operational_state=OperationalBedState(bed.operational_state),
            sensor_state=SensorSignalState(bed.last_sensor_state),
            active_episode_id=bed.active_episode_id,
            pos_x=bed.pos_x,
            pos_z=bed.pos_z,
        )

        previous_state = domain_bed.operational_state.value
        previous_episode_id = domain_bed.active_episode_id

        update_bed_operational_state(
            domain_bed,
            target_state=target_state,
            actor_role=actor_role,
            episode_id=episode_id,
        )

        bed.operational_state = domain_bed.operational_state.value
        bed.active_episode_id = domain_bed.active_episode_id

        state_changed = previous_state != bed.operational_state
        episode_changed = previous_episode_id != bed.active_episode_id

        if state_changed or episode_changed:
            db.add(
                BedStateTransition(
                    bed_id=bed.bed_id,
                    episode_id=bed.active_episode_id or previous_episode_id,
                    from_state=previous_state,
                    to_state=bed.operational_state,
                    trigger_source="STAFF_API",
                    actor_user_id=actor_user_id,
                )
            )

        # The bed update and audit insert are committed atomically.
        db.commit()
        db.refresh(bed)
        return serialize_bed(bed)

    except Exception:
        db.rollback()
        raise

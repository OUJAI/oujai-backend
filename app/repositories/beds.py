from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.db_models import Bed


def list_beds(db: Session) -> list[dict]:
    beds = db.scalars(
        select(Bed).order_by(Bed.bed_id)
    ).all()

    return [
        {
            "bed_id": bed.bed_id,
            "department": bed.department,
            "operational_state": bed.operational_state,
            "sensor_state": bed.last_sensor_state,
            "active_episode_id": bed.active_episode_id,
            "pos_x": bed.pos_x,
            "pos_y": bed.pos_y,
            "pos_z": bed.pos_z,
        }
        for bed in beds
    ]

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.domain import build_initial_30_beds
from app.models.db_models import Bed


def seed_beds(db: Session) -> dict[str, int]:
    initial_beds = build_initial_30_beds()
    inserted = 0
    skipped = 0

    try:
        for bed_id, source in initial_beds.items():
            existing = db.get(Bed, bed_id)

            if existing is not None:
                skipped += 1
                continue

            db.add(
                Bed(
                    bed_id=bed_id,
                    department=source.department.value,
                    pos_x=source.pos_x,
                    pos_y=0.0,
                    pos_z=source.pos_z,
                    operational_state=source.operational_state.value,
                    last_sensor_state=source.sensor_state.value,
                    active_episode_id=source.active_episode_id,
                )
            )
            inserted += 1

        db.commit()

        total = db.scalar(select(func.count()).select_from(Bed))

        return {
            "inserted": inserted,
            "skipped": skipped,
            "total": total or 0,
        }

    except Exception:
        db.rollback()
        raise


def main() -> None:
    with SessionLocal() as db:
        result = seed_beds(db)

    print("OUJAI bed seed completed.")
    print(f"Inserted: {result['inserted']}")
    print(f"Skipped existing: {result['skipped']}")
    print(f"Total beds in database: {result['total']}")


if __name__ == "__main__":
    main()

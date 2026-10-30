from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.domain import Department, build_initial_30_beds
from app.repositories.beds import (
    list_beds as fetch_beds,
    transition_bed_state,
)
from app.schemas.payloads import BedStateUpdateRequest, TelemetryEventSchema
from app.services.bed_state_machine import process_sensor_telemetry


app = FastAPI(
    title="OUJAI - Hospital Digital Twin Backend",
    version="1.0.0",
    description="Modular monolith backend for the 30-bed OUJAI Hospital Digital Twin.",
)

BEDS_STORE = build_initial_30_beds()


@app.get("/api/v1/health")
def health_check():
    counts = {dept.value: 0 for dept in Department}

    for bed in BEDS_STORE.values():
        counts[bed.department.value] += 1

    return {
        "status": "healthy",
        "service": "oujai-backend",
        "total_beds": len(BEDS_STORE),
        "departments": counts,
    }


@app.get("/api/v1/beds")
def list_beds(db: Session = Depends(get_db)):
    return fetch_beds(db)


@app.patch("/api/v1/beds/{bed_id}/state")
def patch_bed_state(
    bed_id: str,
    req: BedStateUpdateRequest,
    db: Session = Depends(get_db),
):
    try:
        return transition_bed_state(
            db=db,
            bed_id=bed_id,
            target_state=req.target_state,
            actor_role=req.actor_role,
            episode_id=req.episode_id,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/telemetry/ingest")
def ingest_telemetry(event: TelemetryEventSchema):
    if event.bed_id not in BEDS_STORE:
        raise HTTPException(
            status_code=404,
            detail=f"Bed {event.bed_id} not found",
        )

    result = process_sensor_telemetry(
        BEDS_STORE[event.bed_id],
        occupied_signal=event.occupied_signal,
        sensor_health=event.sensor_health,
    )

    return result.__dict__

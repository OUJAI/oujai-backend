import logging

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, require_permission, verify_password
from app.db.session import get_db
from app.models.db_models import Bed, User
from app.models.domain import Department, UserRole
from app.repositories.beds import list_beds as fetch_beds, transition_bed_state
from app.repositories.telemetry import ingest_telemetry_event
from app.schemas.payloads import BedStateUpdateRequest, LoginRequest, TelemetryEventSchema

logger = logging.getLogger("oujai-backend")

app = FastAPI(
    title="OUJAI - Hospital Digital Twin Backend",
    version="1.1.0",
    description="FastAPI modular monolith for the synthetic 30-bed OUJAI operational digital twin.",
)


@app.get("/api/v1/health")
def health_check(db: Session = Depends(get_db)):
    counts = {department.value: 0 for department in Department}
    rows = db.execute(
        select(Bed.department, func.count(Bed.bed_id)).group_by(Bed.department)
    ).all()
    for department, count in rows:
        counts[department] = count
    total_beds = sum(counts.values())
    return {
        "status": "healthy",
        "service": "oujai-backend",
        "database": "connected",
        "total_beds": total_beds,
        "departments": counts,
    }


@app.post("/api/v1/auth/token")
def issue_access_token(request: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == request.username))
    if (
        user is None
        or not user.is_active
        or not verify_password(request.password, user.password_hash)
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        token, expires_in = create_access_token(user.id)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "role": UserRole[user.role].value,
    }


@app.get("/api/v1/beds")
def list_beds(
    db: Session = Depends(get_db),
    _actor: User = Depends(require_permission("beds:read")),
):
    return fetch_beds(db)


@app.patch("/api/v1/beds/{bed_id}/state")
def patch_bed_state(
    bed_id: str,
    req: BedStateUpdateRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_permission("beds:write")),
):
    try:
        return transition_bed_state(
            db=db,
            bed_id=bed_id,
            target_state=req.target_state,
            actor_role=UserRole[actor.role],
            episode_id=req.episode_id,
            actor_user_id=actor.id,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/telemetry/ingest", deprecated=True)
def ingest_telemetry(
    event: TelemetryEventSchema,
    db: Session = Depends(get_db),
):
    """Legacy synthetic-only endpoint; MQTT is not an active MVP-1 integration."""
    try:
        return ingest_telemetry_event(db, event)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

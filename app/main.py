import logging

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    create_access_token,
    get_accessible_department,
    get_current_user,
    has_permission,
    require_permission,
    verify_password,
)
from app.db.session import get_db
from app.models.db_models import Bed, User
from app.models.domain import Department, UserRole
from app.repositories.beds import list_beds as fetch_beds, transition_bed_state
from app.schemas.payloads import BedStateUpdateRequest, LoginRequest
from app.api.approved_routes import router as approved_api_router

logger = logging.getLogger("oujai-backend")

app = FastAPI(
    title="OUJAI - Hospital Digital Twin Backend",
    version="1.1.0",
    description="FastAPI modular monolith for the synthetic 30-bed OUJAI operational digital twin.",
)

app.include_router(approved_api_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_allowed_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.get("/api/v1/health")
def health_check(db: Session = Depends(get_db)):
    counts = {department.value: 0 for department in Department}
    try:
        rows = db.execute(
            select(Bed.department, func.count(Bed.bed_id)).group_by(Bed.department)
        ).all()
    except SQLAlchemyError:
        logger.exception("Health check database query failed.")
        return JSONResponse(
            status_code=503,
            content={
                "status": "unhealthy",
                "service": "oujai-backend",
                "database": "unavailable",
            },
        )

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


@app.get("/api/v1/auth/me")
def read_current_user(actor: User = Depends(get_current_user)):
    """Return the authenticated user's server-derived profile and permissions."""
    try:
        role = UserRole[actor.role]
    except KeyError as exc:
        raise HTTPException(status_code=403, detail="User role is not recognized.") from exc

    department_scope = get_accessible_department(actor)
    return {
        "user_id": str(actor.id),
        "username": actor.username,
        "role": role.name,
        "role_label": role.value,
        "assigned_department": department_scope,
        "permissions": sorted(
            permission
            for permission in (
                "beds:read",
                "beds:write",
                "episodes:write",
                "alerts:ack",
                "users:manage",
                "forecasts:read",
            )
            if has_permission(role, permission)
        ),
    }


@app.get("/api/v1/beds")
def list_beds(
    db: Session = Depends(get_db),
    actor: User = Depends(require_permission("beds:read")),
):
    department_scope = get_accessible_department(actor)
    return fetch_beds(db, department=department_scope)


@app.patch("/api/v1/beds/{bed_id}/state")
def patch_bed_state(
    bed_id: str,
    req: BedStateUpdateRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_permission("beds:write")),
):
    department_scope = get_accessible_department(actor)
    try:
        return transition_bed_state(
            db=db,
            bed_id=bed_id,
            target_state=req.target_state,
            actor_role=UserRole[actor.role],
            episode_id=req.episode_id,
            actor_user_id=actor.id,
            allowed_department=department_scope,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/telemetry/ingest", deprecated=True)
def legacy_telemetry_ingest():
    """Retained legacy route; telemetry ingestion is disabled in MVP-1."""
    raise HTTPException(
        status_code=410,
        detail="Telemetry ingestion is retired from the active MVP-1 scope.",
    )

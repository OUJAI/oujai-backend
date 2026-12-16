"""Approved-schema authentication, inventory, and controlled lifecycle API."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.contracts.api_v1 import ApprovedBedResponse, ApprovedBedStatusUpdateRequest
from app.contracts.approved_schema import ApplicationRole
from app.core.approved_security import (
    ApprovedPrincipal,
    authenticate_approved_user,
    create_approved_access_token,
    get_approved_current_user,
    require_approved_permission,
    APPROVED_ROLE_PERMISSIONS,
)
from app.db.session import get_db
from app.models.approved_models import BedRecordModel, DepartmentRecord, RoomRecord
from app.schemas.approved_auth import ApprovedLoginRequest
from app.services.approved_bed_lifecycle import transition_approved_bed

router = APIRouter(prefix="/api/v1/approved", tags=["approved-schema-v1"])


@router.get("/health")
def approved_health(db: Session = Depends(get_db)):
    """Database-backed health and inventory counts for the approved schema."""
    rows = db.execute(
        select(DepartmentRecord.code, func.count(BedRecordModel.bed_id))
        .select_from(DepartmentRecord)
        .outerjoin(RoomRecord, RoomRecord.department_id == DepartmentRecord.department_id)
        .outerjoin(BedRecordModel, BedRecordModel.room_id == RoomRecord.room_id)
        .where(DepartmentRecord.code.in_(("ER", "ICU", "GW")))
        .group_by(DepartmentRecord.code)
    ).all()
    counts = {code: 0 for code in ("ER", "ICU", "GW")}
    counts.update({code: int(count) for code, count in rows})
    return {
        "status": "healthy",
        "service": "oujai-backend-approved",
        "database": "connected",
        "total_beds": sum(counts.values()),
        "departments": counts,
    }


@router.post("/auth/token")
def approved_login(request: ApprovedLoginRequest, db: Session = Depends(get_db)):
    actor = authenticate_approved_user(db, request.email, request.password)
    if actor is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        token, expires_in = create_approved_access_token(actor.user_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Authentication is not configured.") from exc
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "user_id": actor.user_id,
        "role": actor.role_name,
        "department_scope": actor.department_scope,
    }


@router.get("/auth/me")
def approved_me(actor: ApprovedPrincipal = Depends(get_approved_current_user)):
    role = ApplicationRole(actor.role_name)
    return {
        "user_id": actor.user_id,
        "name": actor.name,
        "email": actor.email,
        "role": actor.role_name,
        "department_scope": actor.department_scope,
        "permissions": sorted(APPROVED_ROLE_PERMISSIONS[role]),
    }


@router.get("/beds", response_model=list[ApprovedBedResponse])
def approved_list_beds(
    db: Session = Depends(get_db),
    actor: ApprovedPrincipal = Depends(require_approved_permission("beds:read")),
):
    statement = (
        select(
            BedRecordModel.bed_id,
            BedRecordModel.bed_number,
            DepartmentRecord.code,
            BedRecordModel.status,
            RoomRecord.room_number,
            RoomRecord.floor,
        )
        .join(RoomRecord, RoomRecord.room_id == BedRecordModel.room_id)
        .join(DepartmentRecord, DepartmentRecord.department_id == RoomRecord.department_id)
        .order_by(DepartmentRecord.code, RoomRecord.room_number, BedRecordModel.bed_number)
    )
    if actor.department_scope is not None:
        statement = statement.where(DepartmentRecord.code == actor.department_scope)

    rows = db.execute(statement).all()
    return [
        ApprovedBedResponse(
            bed_id=row.bed_id,
            bed_code=row.bed_number,
            department_code=row.code,
            status=row.status,
            room_number=row.room_number,
            floor=row.floor,
        )
        for row in rows
    ]


@router.post("/beds/{bed_id}/transition")
def approved_transition_bed(
    bed_id: int,
    request: ApprovedBedStatusUpdateRequest,
    db: Session = Depends(get_db),
    actor: ApprovedPrincipal = Depends(require_approved_permission("beds:write")),
):
    return transition_approved_bed(
        db=db,
        bed_id=bed_id,
        target_status=request.target_status,
        actor=actor,
        visit_id=request.visit_id,
        visit_outcome=request.visit_outcome,
    )

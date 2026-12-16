"""SQLAlchemy mappings for the approved 13-table IHODT physical schema.

Keep these mappings faithful to the approved SQL. Application-only policy,
synthetic display labels, and API response models belong in separate layers.
"""
from datetime import datetime

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index,
    Integer, String, Text, UniqueConstraint, func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DepartmentRecord(Base):
    __tablename__ = "department"
    department_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    code: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)


class RoomRecord(Base):
    __tablename__ = "room"
    room_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("department.department_id"), nullable=False)
    room_number: Mapped[str] = mapped_column(String(20), nullable=False)
    floor: Mapped[int] = mapped_column(Integer, nullable=False)
    type: Mapped[str] = mapped_column(String(40), nullable=False)
    __table_args__ = (
        UniqueConstraint("department_id", "room_number"),
        Index("idx_room_department", "department_id"),
    )


class BedRecordModel(Base):
    __tablename__ = "bed"
    __table_args__ = (
        CheckConstraint("status IN ('Available','Reserved','Occupied','Unavailable','CLEANING','MAINTENANCE')", name="ck_bed_status"),
        UniqueConstraint("room_id", "bed_number"),
        Index("idx_bed_room_status", "room_id", "status"),
    )
    bed_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("room.room_id"), nullable=False)
    bed_number: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="Available")


class PatientRecord(Base):
    __tablename__ = "patient"
    patient_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    display_code: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    age_group: Mapped[str | None] = mapped_column(String(20))
    gender: Mapped[str | None] = mapped_column(String(20))


class VisitRecord(Base):
    __tablename__ = "visit"
    __table_args__ = (
        CheckConstraint("status IN ('Admitted','In-Bed','Transferred','Discharged')", name="ck_visit_status"),
        CheckConstraint("discharge_time IS NULL OR discharge_time >= admission_time", name="ck_visit_time"),
        Index("idx_visit_patient", "patient_id"),
        Index("idx_visit_status_admission", "status", "admission_time"),
    )
    visit_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patient.patient_id"), nullable=False)
    admission_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    discharge_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="Admitted")


class BedReservationRecord(Base):
    __tablename__ = "bed_reservation"
    __table_args__ = (
        CheckConstraint("status IN ('Reserved','Fulfilled','Cancelled','Expired')", name="ck_reservation_status"),
        Index("idx_reservation_visit", "visit_id"),
        Index("idx_reservation_bed_status", "bed_id", "status"),
    )
    reservation_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    visit_id: Mapped[int] = mapped_column(ForeignKey("visit.visit_id"), nullable=False)
    bed_id: Mapped[int] = mapped_column(ForeignKey("bed.bed_id"), nullable=False)
    reserved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="Reserved")


class BedAssignmentRecord(Base):
    __tablename__ = "bed_assignment"
    __table_args__ = (
        CheckConstraint("end_time IS NULL OR end_time >= start_time", name="ck_assignment_time"),
        Index("idx_assignment_visit_period", "visit_id", "start_time"),
        Index("idx_assignment_bed_period", "bed_id", "start_time"),
    )
    assignment_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    visit_id: Mapped[int] = mapped_column(ForeignKey("visit.visit_id"), nullable=False)
    bed_id: Mapped[int] = mapped_column(ForeignKey("bed.bed_id"), nullable=False)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PatientTransferRecord(Base):
    __tablename__ = "patient_transfer"
    __table_args__ = (
        CheckConstraint("from_bed_id IS DISTINCT FROM to_bed_id", name="ck_transfer_distinct_beds"),
        CheckConstraint("completed_at IS NULL OR completed_at >= requested_at", name="ck_transfer_time"),
        CheckConstraint("status IN ('Requested','In-Progress','Completed','Cancelled')", name="ck_transfer_status"),
        Index("idx_transfer_visit_status", "visit_id", "status"),
    )
    transfer_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    visit_id: Mapped[int] = mapped_column(ForeignKey("visit.visit_id"), nullable=False)
    from_bed_id: Mapped[int | None] = mapped_column(ForeignKey("bed.bed_id"))
    to_bed_id: Mapped[int | None] = mapped_column(ForeignKey("bed.bed_id"))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="Requested")


class BedStatusHistoryRecord(Base):
    __tablename__ = "bed_status_history"
    __table_args__ = (
        CheckConstraint("new_status IN ('Available','Reserved','Occupied','Unavailable','CLEANING','MAINTENANCE')", name="ck_bed_history_status"),
        Index("idx_bed_history_bed_changed", "bed_id", "changed_at"),
    )
    history_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bed_id: Mapped[int] = mapped_column(ForeignKey("bed.bed_id"), nullable=False)
    old_status: Mapped[str | None] = mapped_column(String(20))
    new_status: Mapped[str] = mapped_column(String(20), nullable=False)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class RoleRecord(Base):
    __tablename__ = "role"
    role_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)


class AppUserRecord(Base):
    __tablename__ = "app_user"
    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("role.role_id"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(254), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class AuditLogRecord(Base):
    __tablename__ = "audit_log"
    __table_args__ = (Index("idx_audit_log_user_created", "user_id", "created_at"),)
    # PostgreSQL keeps the approved BIGINT identity; SQLite uses INTEGER so its
    # test dialect can exercise generated keys without changing production DDL.
    log_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.user_id"))
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class AlertRecord(Base):
    __tablename__ = "alert"
    __table_args__ = (
        CheckConstraint("severity IN ('Low','Medium','High','Critical')", name="ck_alert_severity"),
        CheckConstraint("status IN ('Open','Acknowledged','Resolved','Dismissed')", name="ck_alert_status"),
        Index("idx_alert_user_status", "user_id", "status"),
    )
    alert_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.user_id"))
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="Open")

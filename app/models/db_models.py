import uuid
from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('ADMIN', 'BED_MANAGER', 'NURSE', 'DOCTOR', 'VIEWER')",
            name="ck_users_role",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    username: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(
        String(20), nullable=False, default="VIEWER"
    )
    assigned_department: Mapped[str | None] = mapped_column(
        String(3), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )


class SyntheticEpisode(Base):
    __tablename__ = "synthetic_episodes"
    __table_args__ = (
        CheckConstraint("acuity_level BETWEEN 1 AND 5", name="ck_episode_acuity"),
        CheckConstraint(
            "status IN ('ACTIVE', 'DISCHARGED')",
            name="ck_episode_status",
        ),
    )

    episode_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    synthetic_patient_code: Mapped[str] = mapped_column(
        String(32), nullable=False
    )
    age_bracket: Mapped[str] = mapped_column(String(16), nullable=False)
    acuity_level: Mapped[int] = mapped_column(Integer, nullable=False)
    admitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    discharged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="ACTIVE"
    )


class Bed(Base):
    __tablename__ = "beds"
    __table_args__ = (
        CheckConstraint(
            "department IN ('ER', 'ICU', 'GW')",
            name="ck_beds_department",
        ),
        CheckConstraint(
            "operational_state IN "
            "('AVAILABLE', 'OCCUPIED', 'RESERVED', 'CLEANING', 'MAINTENANCE')",
            name="ck_beds_operational_state",
        ),
        CheckConstraint(
            "last_sensor_state IN "
            "('OCCUPIED_SIGNAL', 'EMPTY_SIGNAL', 'SENSOR_FAULT')",
            name="ck_beds_sensor_state",
        ),
    )

    bed_id: Mapped[str] = mapped_column(String(10), primary_key=True)
    department: Mapped[str] = mapped_column(String(3), nullable=False)
    room_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    pos_x: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    pos_y: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    pos_z: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    operational_state: Mapped[str] = mapped_column(
        String(20), nullable=False, default="AVAILABLE"
    )
    last_sensor_state: Mapped[str] = mapped_column(
        String(20), nullable=False, default="EMPTY_SIGNAL"
    )
    active_episode_id: Mapped[str | None] = mapped_column(
        String(40),
        ForeignKey("synthetic_episodes.episode_id"),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class BedStateTransition(Base):
    __tablename__ = "bed_state_transitions"
    __table_args__ = (
        CheckConstraint(
            "trigger_source IN ('STAFF_API', 'MQTT_RULE', 'SYSTEM_SEED')",
            name="ck_transition_trigger_source",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bed_id: Mapped[str] = mapped_column(
        String(10), ForeignKey("beds.bed_id"), nullable=False
    )
    episode_id: Mapped[str | None] = mapped_column(
        String(40),
        ForeignKey("synthetic_episodes.episode_id"),
        nullable=True,
    )
    from_state: Mapped[str] = mapped_column(String(20), nullable=False)
    to_state: Mapped[str] = mapped_column(String(20), nullable=False)
    trigger_source: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    transitioned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PatientTransfer(Base):
    __tablename__ = "patient_transfers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    episode_id: Mapped[str] = mapped_column(
        String(40),
        ForeignKey("synthetic_episodes.episode_id"),
        nullable=False,
    )
    from_department: Mapped[str] = mapped_column(String(3), nullable=False)
    from_bed_id: Mapped[str] = mapped_column(
        String(10), ForeignKey("beds.bed_id"), nullable=False
    )
    to_department: Mapped[str] = mapped_column(String(3), nullable=False)
    to_bed_id: Mapped[str] = mapped_column(
        String(10), ForeignKey("beds.bed_id"), nullable=False
    )
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class TelemetryEvent(Base):
    __tablename__ = "telemetry_events"
    __table_args__ = (
        Index("ix_telemetry_events_event_id", "event_id"),
        Index("ix_telemetry_events_bed_recorded", "bed_id", "recorded_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(100), nullable=False)
    bed_id: Mapped[str] = mapped_column(
        String(10), ForeignKey("beds.bed_id"), nullable=False
    )
    pressure_kpa: Mapped[float] = mapped_column(Float, nullable=False)
    occupied_signal: Mapped[bool] = mapped_column(Boolean, nullable=False)
    sensor_health: Mapped[str] = mapped_column(String(20), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class OperationalAlert(Base):
    __tablename__ = "operational_alerts"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('INFO', 'WARNING', 'CRITICAL')",
            name="ck_alert_severity",
        ),
        CheckConstraint(
            "status IN ('OPEN', 'ACKNOWLEDGED', 'RESOLVED')",
            name="ck_alert_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bed_id: Mapped[str] = mapped_column(
        String(10), ForeignKey("beds.bed_id"), nullable=False
    )
    department: Mapped[str] = mapped_column(String(3), nullable=False)
    severity: Mapped[str] = mapped_column(String(12), nullable=False)
    alert_type: Mapped[str] = mapped_column(String(80), nullable=False)
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="OPEN"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    acknowledged_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class BedDemandForecast(Base):
    __tablename__ = "bed_demand_forecasts"
    __table_args__ = (
        CheckConstraint(
            "horizon_hours IN (24, 48, 72)",
            name="ck_forecast_horizon",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    forecast_run_id: Mapped[str] = mapped_column(String(80), nullable=False)
    department: Mapped[str] = mapped_column(String(3), nullable=False)
    target_timestamp_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    horizon_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    predicted_occupied_beds: Mapped[float] = mapped_column(Float, nullable=False)
    lower_ci_90: Mapped[float] = mapped_column(Float, nullable=False)
    upper_ci_90: Mapped[float] = mapped_column(Float, nullable=False)
    baseline_occupied_beds: Mapped[float] = mapped_column(Float, nullable=False)
    model_version: Mapped[str] = mapped_column(String(80), nullable=False)

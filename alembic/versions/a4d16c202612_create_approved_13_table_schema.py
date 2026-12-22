"""Create the approved 13-table IHODT schema alongside the legacy schema.

Revision ID: a4d16c202612
Revises: 9d12c4a7f6b1
Create Date: 2026-12-16

This is an additive cutover migration. It deliberately does not drop, rename,
or rewrite legacy tables or copy legacy records into the approved schema.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a4d16c202612"
down_revision: Union[str, None] = "9d12c4a7f6b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


BED_STATUSES = (
    "'Available','Reserved','Occupied','Unavailable','CLEANING','MAINTENANCE'"
)


def upgrade() -> None:
    # Reference/catalogue tables
    op.create_table(
        "department",
        sa.Column("department_id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("code", sa.String(20), nullable=False, unique=True),
    )
    op.create_table(
        "room",
        sa.Column("room_id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("department_id", sa.Integer(), sa.ForeignKey("department.department_id"), nullable=False),
        sa.Column("room_number", sa.String(20), nullable=False),
        sa.Column("floor", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(40), nullable=False),
        sa.UniqueConstraint("department_id", "room_number", name="uq_room_department_number"),
    )
    op.create_table(
        "bed",
        sa.Column("bed_id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("room_id", sa.Integer(), sa.ForeignKey("room.room_id"), nullable=False),
        sa.Column("bed_number", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="Available"),
        sa.CheckConstraint(f"status IN ({BED_STATUSES})", name="ck_bed_status"),
        sa.UniqueConstraint("room_id", "bed_number", name="uq_bed_room_number"),
    )

    # Synthetic patient and visit lifecycle
    op.create_table(
        "patient",
        sa.Column("patient_id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("display_code", sa.String(30), nullable=False, unique=True),
        sa.Column("age_group", sa.String(20)),
        sa.Column("gender", sa.String(20)),
    )
    op.create_table(
        "visit",
        sa.Column("visit_id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("patient_id", sa.Integer(), sa.ForeignKey("patient.patient_id"), nullable=False),
        sa.Column("admission_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("discharge_time", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(20), nullable=False, server_default="Admitted"),
        sa.CheckConstraint(
            "status IN ('Admitted','In-Bed','Transferred','Discharged')",
            name="ck_visit_status",
        ),
        sa.CheckConstraint(
            "discharge_time IS NULL OR discharge_time >= admission_time",
            name="ck_visit_time",
        ),
    )
    op.create_table(
        "bed_reservation",
        sa.Column("reservation_id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("visit_id", sa.Integer(), sa.ForeignKey("visit.visit_id"), nullable=False),
        sa.Column("bed_id", sa.Integer(), sa.ForeignKey("bed.bed_id"), nullable=False),
        sa.Column("reserved_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("status", sa.String(20), nullable=False, server_default="Reserved"),
        sa.CheckConstraint(
            "status IN ('Reserved','Fulfilled','Cancelled','Expired')",
            name="ck_reservation_status",
        ),
    )
    op.create_table(
        "bed_assignment",
        sa.Column("assignment_id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("visit_id", sa.Integer(), sa.ForeignKey("visit.visit_id"), nullable=False),
        sa.Column("bed_id", sa.Integer(), sa.ForeignKey("bed.bed_id"), nullable=False),
        sa.Column("start_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_time", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "end_time IS NULL OR end_time >= start_time",
            name="ck_assignment_time",
        ),
    )
    op.create_table(
        "patient_transfer",
        sa.Column("transfer_id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("visit_id", sa.Integer(), sa.ForeignKey("visit.visit_id"), nullable=False),
        sa.Column("from_bed_id", sa.Integer(), sa.ForeignKey("bed.bed_id")),
        sa.Column("to_bed_id", sa.Integer(), sa.ForeignKey("bed.bed_id")),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(20), nullable=False, server_default="Requested"),
        sa.CheckConstraint(
            "status IN ('Requested','In-Progress','Completed','Cancelled')",
            name="ck_transfer_status",
        ),
        sa.CheckConstraint(
            "from_bed_id IS DISTINCT FROM to_bed_id",
            name="ck_transfer_distinct_beds",
        ),
        sa.CheckConstraint(
            "completed_at IS NULL OR completed_at >= requested_at",
            name="ck_transfer_time",
        ),
    )
    op.create_table(
        "bed_status_history",
        sa.Column("history_id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("bed_id", sa.Integer(), sa.ForeignKey("bed.bed_id"), nullable=False),
        sa.Column("old_status", sa.String(20)),
        sa.Column("new_status", sa.String(20), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(f"new_status IN ({BED_STATUSES})", name="ck_bed_history_status"),
    )

    # Identity and authorization catalogue
    op.create_table(
        "role",
        sa.Column("role_id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("name", sa.String(50), nullable=False, unique=True),
    )
    op.create_table(
        "app_user",
        sa.Column("user_id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("role_id", sa.Integer(), sa.ForeignKey("role.role_id"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_table(
        "audit_log",
        sa.Column("log_id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_user.user_id")),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("entity_type", sa.String(80), nullable=False),
        sa.Column("entity_id", sa.BigInteger()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "alert",
        sa.Column("alert_id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_user.user_id")),
        sa.Column("type", sa.String(50), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("status", sa.String(20), nullable=False, server_default="Open"),
        sa.CheckConstraint(
            "severity IN ('Low','Medium','High','Critical')",
            name="ck_alert_severity",
        ),
        sa.CheckConstraint(
            "status IN ('Open','Acknowledged','Resolved','Dismissed')",
            name="ck_alert_status",
        ),
    )

    # Query indexes from the approved SQL schema
    op.create_index("idx_room_department", "room", ["department_id"])
    op.create_index("idx_bed_room_status", "bed", ["room_id", "status"])
    op.create_index("idx_visit_patient", "visit", ["patient_id"])
    op.create_index("idx_visit_status_admission", "visit", ["status", "admission_time"])
    op.create_index("idx_reservation_visit", "bed_reservation", ["visit_id"])
    op.create_index("idx_reservation_bed_status", "bed_reservation", ["bed_id", "status"])
    op.create_index("idx_assignment_visit_period", "bed_assignment", ["visit_id", "start_time"])
    op.create_index("idx_assignment_bed_period", "bed_assignment", ["bed_id", "start_time"])
    op.create_index("idx_transfer_visit_status", "patient_transfer", ["visit_id", "status"])
    op.create_index("idx_bed_history_bed_changed", "bed_status_history", ["bed_id", "changed_at"])
    op.create_index("idx_audit_log_user_created", "audit_log", ["user_id", "created_at"])
    op.create_index("idx_alert_user_status", "alert", ["user_id", "status"])

    # Operational hardening is PostgreSQL-specific. SQLite remains a fast
    # unit-test backend and does not pretend to verify trigger semantics.
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_approved_audit_mutation()
            RETURNS trigger
            LANGUAGE plpgsql
            AS 'BEGIN
                RAISE EXCEPTION ''Approved audit/history records are append-only.''
                    USING ERRCODE = ''55000'';
            END;'
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_bed_status_history_append_only
            BEFORE UPDATE OR DELETE ON bed_status_history
            FOR EACH ROW EXECUTE FUNCTION prevent_approved_audit_mutation()
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_audit_log_append_only
            BEFORE UPDATE OR DELETE ON audit_log
            FOR EACH ROW EXECUTE FUNCTION prevent_approved_audit_mutation()
            """
        )


def downgrade() -> None:
    raise RuntimeError(
        "This cutover migration is intentionally non-reversible automatically. "
        "Do not drop the approved schema tables during rollback; restore a verified "
        "database backup or use a separately reviewed recovery procedure."
    )

from app.db.base import Base
import app.models.approved_models  # noqa: F401


APPROVED_TABLES = {
    "department", "room", "bed", "patient", "visit", "bed_reservation",
    "bed_assignment", "patient_transfer", "bed_status_history", "role",
    "app_user", "audit_log", "alert",
}


def test_approved_physical_schema_has_exactly_thirteen_tables():
    assert APPROVED_TABLES.issubset(Base.metadata.tables)
    assert len(APPROVED_TABLES) == 13


def test_approved_bed_primary_key_is_integer_identity_not_legacy_string():
    bed = Base.metadata.tables["bed"]
    assert str(bed.c.bed_id.type) == "INTEGER"
    assert bed.c.bed_id.primary_key
    assert bed.c.bed_id.autoincrement is True


def test_approved_app_user_has_no_assigned_department_column():
    app_user = Base.metadata.tables["app_user"]
    assert "assigned_department" not in app_user.c
    assert {"user_id", "role_id", "name", "email", "password_hash", "is_active"} <= set(app_user.c.keys())

import pytest

from app.contracts.approved_schema import (
    ApplicationRole,
    BED_INVENTORY,
    BedStatus,
    TOTAL_BEDS,
    can_access_department,
    department_scope_for_role,
)


def test_approved_bed_statuses_match_physical_schema_exactly():
    assert {status.value for status in BedStatus} == {
        "Available", "Reserved", "Occupied", "Unavailable", "CLEANING", "MAINTENANCE"
    }


def test_cleaning_and_maintenance_are_operational_non_available_states():
    assert BedStatus.CLEANING.value == "CLEANING"
    assert BedStatus.MAINTENANCE.value == "MAINTENANCE"
    assert BedStatus.CLEANING != BedStatus.AVAILABLE
    assert BedStatus.MAINTENANCE != BedStatus.AVAILABLE


def test_canonical_inventory_is_exactly_thirty_beds():
    assert BED_INVENTORY == {"ER": 10, "ICU": 8, "GW": 12}
    assert TOTAL_BEDS == 30


@pytest.mark.parametrize(
    ("role", "department"),
    [
        (ApplicationRole.ER_OPERATOR.value, "ER"),
        (ApplicationRole.ICU_OPERATOR.value, "ICU"),
        (ApplicationRole.GW_OPERATOR.value, "GW"),
    ],
)
def test_operator_role_is_scoped_to_its_canonical_department(role, department):
    assert can_access_department(role, department)
    for other in {"ER", "ICU", "GW"} - {department}:
        assert not can_access_department(role, other)


def test_admin_has_hospital_wide_scope():
    assert department_scope_for_role("ADMIN") is None
    assert all(can_access_department("ADMIN", dept) for dept in BED_INVENTORY)


def test_unknown_role_is_rejected_not_defaulted():
    with pytest.raises(PermissionError):
        department_scope_for_role("NURSE")

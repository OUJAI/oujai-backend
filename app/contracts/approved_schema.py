"""Canonical application contract for the approved 13-table IHODT schema.

This module is deliberately independent from legacy ORM models. The approved
physical schema uses integer identity keys and title-cased status literals,
with CLEANING and MAINTENANCE retained as legacy-compatible operational states.
API DTOs and authorization policy must adapt to this contract; they must not
mutate the physical schema to fit legacy application models.
"""
from enum import StrEnum


class BedStatus(StrEnum):
    AVAILABLE = "Available"
    RESERVED = "Reserved"
    OCCUPIED = "Occupied"
    UNAVAILABLE = "Unavailable"
    CLEANING = "CLEANING"
    MAINTENANCE = "MAINTENANCE"


class VisitStatus(StrEnum):
    ADMITTED = "Admitted"
    IN_BED = "In-Bed"
    TRANSFERRED = "Transferred"
    DISCHARGED = "Discharged"


class ReservationStatus(StrEnum):
    RESERVED = "Reserved"
    FULFILLED = "Fulfilled"
    CANCELLED = "Cancelled"
    EXPIRED = "Expired"


class TransferStatus(StrEnum):
    REQUESTED = "Requested"
    IN_PROGRESS = "In-Progress"
    COMPLETED = "Completed"
    CANCELLED = "Cancelled"


class AlertSeverity(StrEnum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"
    CRITICAL = "Critical"


class AlertStatus(StrEnum):
    OPEN = "Open"
    ACKNOWLEDGED = "Acknowledged"
    RESOLVED = "Resolved"
    DISMISSED = "Dismissed"


class ApplicationRole(StrEnum):
    ADMIN = "ADMIN"
    ER_OPERATOR = "ER_OPERATOR"
    ICU_OPERATOR = "ICU_OPERATOR"
    GW_OPERATOR = "GW_OPERATOR"


DEPARTMENT_BY_ROLE: dict[ApplicationRole, str | None] = {
    ApplicationRole.ADMIN: None,
    ApplicationRole.ER_OPERATOR: "ER",
    ApplicationRole.ICU_OPERATOR: "ICU",
    ApplicationRole.GW_OPERATOR: "GW",
}

BED_INVENTORY = {"ER": 10, "ICU": 8, "GW": 12}
TOTAL_BEDS = sum(BED_INVENTORY.values())


def department_scope_for_role(role_name: str) -> str | None:
    """Resolve scope from the authenticated DB role; reject unknown role names."""
    try:
        role = ApplicationRole(role_name)
    except ValueError as exc:
        raise PermissionError("User role is not recognized.") from exc
    return DEPARTMENT_BY_ROLE[role]


def can_access_department(role_name: str, department_code: str) -> bool:
    """ADMIN is hospital-wide; operator roles are restricted to one department."""
    scope = department_scope_for_role(role_name)
    return scope is None or scope == department_code

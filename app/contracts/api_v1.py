"""Versioned public DTOs for the approved 13-table database contract.

Physical identifiers remain integers. Human-readable bed codes are a separate
field sourced from bed.bed_number (e.g. ER-01); they are never used as PKs.
"""
from pydantic import BaseModel, ConfigDict, Field

from app.contracts.approved_schema import BedStatus, VisitStatus


class ApprovedBedResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bed_id: int = Field(gt=0)
    bed_code: str = Field(min_length=1, max_length=20)
    department_code: str = Field(pattern=r"^(ER|ICU|GW)$")
    status: BedStatus
    room_number: str = Field(min_length=1, max_length=20)
    floor: int


class ApprovedBedStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_status: BedStatus
    visit_id: int | None = Field(default=None, gt=0)
    visit_outcome: VisitStatus | None = None

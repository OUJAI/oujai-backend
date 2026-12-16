import pytest
from pydantic import ValidationError

from app.contracts.api_v1 import ApprovedBedResponse, ApprovedBedStatusUpdateRequest


def test_bed_response_uses_integer_database_id_and_separate_display_code():
    bed = ApprovedBedResponse(
        bed_id=17,
        bed_code="ICU-01",
        department_code="ICU",
        status="Available",
        room_number="SYN-ICU-01",
        floor=0,
    )
    assert bed.bed_id == 17
    assert bed.bed_code == "ICU-01"
    assert bed.status == "Available"


def test_bed_response_rejects_string_primary_key_and_unknown_department():
    with pytest.raises(ValidationError):
        ApprovedBedResponse(
            bed_id="ICU-01",
            bed_code="ICU-01",
            department_code="ICU",
            status="Available",
            room_number="SYN-ICU-01",
            floor=0,
        )
    with pytest.raises(ValidationError):
        ApprovedBedResponse(
            bed_id=17,
            bed_code="ICU-01",
            department_code="UNKNOWN",
            status="Available",
            room_number="SYN-ICU-01",
            floor=0,
        )


def test_bed_response_does_not_accept_legacy_sensor_or_map_fields():
    with pytest.raises(ValidationError):
        ApprovedBedResponse(
            bed_id=17,
            bed_code="ICU-01",
            department_code="ICU",
            status="Available",
            room_number="SYN-ICU-01",
            floor=0,
            sensor_state="EMPTY_SIGNAL",
        )


def test_status_update_uses_approved_six_state_enum():
    assert ApprovedBedStatusUpdateRequest(target_status="CLEANING").target_status == "CLEANING"
    assert ApprovedBedStatusUpdateRequest(target_status="MAINTENANCE").target_status == "MAINTENANCE"
    with pytest.raises(ValidationError):
        ApprovedBedStatusUpdateRequest(target_status="OUT_OF_SERVICE")

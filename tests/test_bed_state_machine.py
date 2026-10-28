import pytest
from app.models.domain import (
    AlertSeverity,
    BedRecord,
    Department,
    OperationalBedState,
    SensorSignalState,
    UserRole,
    build_initial_30_beds,
)
from app.services.bed_state_machine import process_sensor_telemetry, update_bed_operational_state

def test_30_bed_inventory_distribution():
    beds = build_initial_30_beds()
    assert len(beds) == 30
    assert sum(1 for b in beds.values() if b.department == Department.ER) == 10
    assert sum(1 for b in beds.values() if b.department == Department.ICU) == 8
    assert sum(1 for b in beds.values() if b.department == Department.GW) == 12

@pytest.mark.parametrize(
    "locked_state,expected_severity",
    [
        (OperationalBedState.CLEANING, AlertSeverity.CRITICAL),
        (OperationalBedState.MAINTENANCE, AlertSeverity.CRITICAL),
        (OperationalBedState.RESERVED, AlertSeverity.INFO),
    ],
)
def test_sensor_never_overwrites_staff_controlled_states(locked_state, expected_severity):
    bed = BedRecord(bed_id="ICU-01", department=Department.ICU, operational_state=locked_state)
    res = process_sensor_telemetry(bed, occupied_signal=True)
    assert res.state_overwritten is False
    assert bed.operational_state == locked_state
    assert bed.sensor_state == SensorSignalState.OCCUPIED_SIGNAL
    assert res.alert_severity == expected_severity

def test_rbac_blocks_viewer_and_doctor_from_direct_bed_housekeeping_state_change():
    bed = BedRecord(bed_id="ER-01", department=Department.ER, operational_state=OperationalBedState.AVAILABLE)
    with pytest.raises(PermissionError):
        update_bed_operational_state(bed, OperationalBedState.CLEANING, actor_role=UserRole.VIEWER)
    with pytest.raises(PermissionError):
        update_bed_operational_state(bed, OperationalBedState.CLEANING, actor_role=UserRole.DOCTOR)

def test_nurse_and_bed_manager_can_transition_bed_state():
    bed = BedRecord(bed_id="GW-05", department=Department.GW, operational_state=OperationalBedState.AVAILABLE)
    update_bed_operational_state(
        bed, OperationalBedState.OCCUPIED, actor_role=UserRole.NURSE, episode_id="EPI-SYN-2026-0001"
    )
    assert bed.operational_state == OperationalBedState.OCCUPIED
    assert bed.active_episode_id == "EPI-SYN-2026-0001"

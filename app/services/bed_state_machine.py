from dataclasses import dataclass
from typing import Optional
from app.models.domain import (
    AlertSeverity,
    BedRecord,
    OperationalBedState,
    SensorSignalState,
    UserRole,
)
from app.core.security import has_permission

STAFF_PROTECTED_STATES = {
    OperationalBedState.RESERVED,
    OperationalBedState.CLEANING,
    OperationalBedState.MAINTENANCE,
}

@dataclass
class TelemetryEvaluationResult:
    bed_id: str
    operational_state_before: OperationalBedState
    operational_state_after: OperationalBedState
    sensor_state_after: SensorSignalState
    state_overwritten: bool
    alert_severity: Optional[AlertSeverity] = None
    alert_message: Optional[str] = None

def process_sensor_telemetry(bed: BedRecord, occupied_signal: bool, sensor_health: str = "OK") -> TelemetryEvaluationResult:
    """
    Evaluate incoming MQTT pressure-sensor telemetry against the authoritative operational bed state.
    Sensor signals NEVER automatically overwrite RESERVED, CLEANING, or MAINTENANCE states.
    """
    prev_op_state = bed.operational_state
    if sensor_health != "OK":
        bed.sensor_state = SensorSignalState.SENSOR_FAULT
        return TelemetryEvaluationResult(
            bed_id=bed.bed_id,
            operational_state_before=prev_op_state,
            operational_state_after=bed.operational_state,
            sensor_state_after=bed.sensor_state,
            state_overwritten=False,
            alert_severity=AlertSeverity.WARNING,
            alert_message=f"Sensor fault reported on {bed.bed_id}.",
        )

    new_sensor_state = (
        SensorSignalState.OCCUPIED_SIGNAL if occupied_signal else SensorSignalState.EMPTY_SIGNAL
    )
    bed.sensor_state = new_sensor_state

    # Rule 1: Protect staff-controlled states (RESERVED, CLEANING, MAINTENANCE)
    if bed.operational_state in STAFF_PROTECTED_STATES:
        if new_sensor_state == SensorSignalState.OCCUPIED_SIGNAL:
            severity = (
                AlertSeverity.INFO
                if bed.operational_state == OperationalBedState.RESERVED
                else AlertSeverity.CRITICAL
            )
            return TelemetryEvaluationResult(
                bed_id=bed.bed_id,
                operational_state_before=prev_op_state,
                operational_state_after=bed.operational_state,
                sensor_state_after=new_sensor_state,
                state_overwritten=False,
                alert_severity=severity,
                alert_message=(
                    f"Physical occupancy signal on {bed.bed_id} while in staff-locked state "
                    f"{bed.operational_state.value}. State NOT overwritten."
                ),
            )
        return TelemetryEvaluationResult(
            bed_id=bed.bed_id,
            operational_state_before=prev_op_state,
            operational_state_after=bed.operational_state,
            sensor_state_after=new_sensor_state,
            state_overwritten=False,
        )

    # Rule 2: AVAILABLE bed receiving unexpected pressure signal generates alert without auto-admitting
    if bed.operational_state == OperationalBedState.AVAILABLE and new_sensor_state == SensorSignalState.OCCUPIED_SIGNAL:
        return TelemetryEvaluationResult(
            bed_id=bed.bed_id,
            operational_state_before=prev_op_state,
            operational_state_after=bed.operational_state,
            sensor_state_after=new_sensor_state,
            state_overwritten=False,
            alert_severity=AlertSeverity.WARNING,
            alert_message=f"Unassigned pressure detected on AVAILABLE bed {bed.bed_id}. Confirm admission.",
        )

    # Rule 3: OCCUPIED bed with empty signal alerts nurse without auto-discharging
    if bed.operational_state == OperationalBedState.OCCUPIED and new_sensor_state == SensorSignalState.EMPTY_SIGNAL:
        return TelemetryEvaluationResult(
            bed_id=bed.bed_id,
            operational_state_before=prev_op_state,
            operational_state_after=bed.operational_state,
            sensor_state_after=new_sensor_state,
            state_overwritten=False,
            alert_severity=AlertSeverity.INFO,
            alert_message=f"Active patient bed {bed.bed_id} reports empty pressure signal.",
        )

    return TelemetryEvaluationResult(
        bed_id=bed.bed_id,
        operational_state_before=prev_op_state,
        operational_state_after=bed.operational_state,
        sensor_state_after=new_sensor_state,
        state_overwritten=False,
    )

def update_bed_operational_state(
    bed: BedRecord,
    target_state: OperationalBedState,
    actor_role: UserRole,
    episode_id: Optional[str] = None,
) -> BedRecord:
    """Transition authoritative operational bed state when requested by an authorized staff role."""
    if not has_permission(actor_role, "beds:write"):
        raise PermissionError(f"Role '{actor_role.value}' is not authorized to change bed operational states.")
    if target_state == OperationalBedState.OCCUPIED and not episode_id and not bed.active_episode_id:
        raise ValueError("Transitioning bed to OCCUPIED requires a synthetic episode_id.")
    bed.operational_state = target_state
    if target_state == OperationalBedState.OCCUPIED and episode_id:
        bed.active_episode_id = episode_id
    elif target_state in {OperationalBedState.AVAILABLE, OperationalBedState.CLEANING, OperationalBedState.MAINTENANCE}:
        bed.active_episode_id = None
    return bed

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.db_models import Bed, TelemetryEvent, OperationalAlert
from app.models.domain import (
    AlertSeverity,
    BedRecord,
    Department,
    OperationalBedState,
    SensorSignalState,
)
from app.schemas.payloads import TelemetryEventSchema
from app.services.bed_state_machine import process_sensor_telemetry


def parse_utc_timestamp(value: str) -> datetime:
    try:
        normalized = value.replace("Z", "+00:00")
        timestamp = datetime.fromisoformat(normalized)
    except (TypeError, ValueError) as exc:
        raise ValueError("timestamp_utc must be a valid ISO 8601 timestamp.") from exc

    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("timestamp_utc must include a timezone.")

    return timestamp.astimezone(timezone.utc)


def determine_alert_type(
    operational_state: OperationalBedState,
    sensor_health: str,
) -> str:
    if sensor_health != "OK":
        return "SENSOR_FAULT"

    if operational_state == OperationalBedState.AVAILABLE:
        return "UNASSIGNED_OCCUPANCY"

    if operational_state in {
        OperationalBedState.RESERVED,
        OperationalBedState.CLEANING,
        OperationalBedState.MAINTENANCE,
    }:
        return "PROTECTED_STATE_OCCUPANCY"

    return "OCCUPANCY_DISCREPANCY"


def ingest_telemetry_event(
    db: Session,
    event: TelemetryEventSchema,
) -> dict:
    bed = db.get(Bed, event.bed_id)

    if bed is None:
        raise LookupError(f"Bed {event.bed_id} not found")

    if bed.department != event.department.value:
        raise ValueError(
            f"Department mismatch for bed {event.bed_id}: "
            f"expected {bed.department}, received {event.department.value}."
        )

    recorded_at = parse_utc_timestamp(event.timestamp_utc)

    domain_bed = BedRecord(
        bed_id=bed.bed_id,
        department=Department(bed.department),
        operational_state=OperationalBedState(bed.operational_state),
        sensor_state=SensorSignalState(bed.last_sensor_state),
        active_episode_id=bed.active_episode_id,
        pos_x=bed.pos_x,
        pos_z=bed.pos_z,
    )

    try:
        result = process_sensor_telemetry(
            domain_bed,
            occupied_signal=event.occupied_signal,
            sensor_health=event.sensor_health,
        )

        db.add(
            TelemetryEvent(
                event_id=event.event_id,
                bed_id=bed.bed_id,
                pressure_kpa=event.pressure_kpa,
                occupied_signal=event.occupied_signal,
                sensor_health=event.sensor_health,
                recorded_at=recorded_at,
            )
        )

        # Persist the sensor signal without changing operational state.
        bed.last_sensor_state = result.sensor_state_after.value

        if result.alert_severity is not None:
            db.add(
                OperationalAlert(
                    bed_id=bed.bed_id,
                    department=bed.department,
                    severity=result.alert_severity.value,
                    alert_type=determine_alert_type(
                        domain_bed.operational_state,
                        event.sensor_health,
                    ),
                    message=result.alert_message or "Sensor discrepancy detected.",
                    status="OPEN",
                )
            )

        db.commit()

        return {
            "bed_id": result.bed_id,
            "operational_state_before": result.operational_state_before.value,
            "operational_state_after": result.operational_state_after.value,
            "sensor_state_after": result.sensor_state_after.value,
            "state_overwritten": result.state_overwritten,
            "alert_severity": (
                result.alert_severity.value
                if result.alert_severity is not None
                else None
            ),
            "alert_message": result.alert_message,
        }

    except Exception:
        db.rollback()
        raise

from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.models.domain import Department, OperationalBedState, UserRole


class TelemetryEventSchema(BaseModel):
    schema_version: Literal["1.0"] = "1.0"
    event_id: str = Field(
        min_length=1,
        max_length=100,
        pattern=r"^evt-syn-",
    )
    timestamp_utc: str = Field(min_length=1)
    department: Department
    bed_id: str = Field(min_length=1, max_length=10)
    pressure_kpa: float = Field(ge=0.0, le=50.0)
    occupied_signal: bool
    sensor_health: Literal["OK", "SENSOR_FAULT"] = "OK"
    battery_pct: int = Field(default=100, ge=0, le=100)
    is_synthetic: Literal[True] = True


class BedStateUpdateRequest(BaseModel):
    target_state: OperationalBedState
    actor_role: UserRole
    episode_id: Optional[str] = None

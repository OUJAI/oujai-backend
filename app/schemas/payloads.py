from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.domain import Department, OperationalBedState


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256)


class BedStateUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_state: OperationalBedState
    episode_id: str | None = Field(default=None, min_length=1, max_length=40)


class TelemetryEventSchema(BaseModel):
    """Legacy synthetic telemetry payload retained for historical compatibility."""

    schema_version: Literal["1.0"] = "1.0"
    event_id: str = Field(min_length=1, max_length=100, pattern=r"^evt-syn-")
    timestamp_utc: str = Field(min_length=1)
    department: Department
    bed_id: str = Field(min_length=1, max_length=10)
    pressure_kpa: float = Field(ge=0.0, le=50.0)
    occupied_signal: bool
    sensor_health: Literal["OK", "SENSOR_FAULT"] = "OK"
    battery_pct: int = Field(default=100, ge=0, le=100)
    is_synthetic: Literal[True] = True

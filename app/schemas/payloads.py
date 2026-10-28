from pydantic import BaseModel, Field
from typing import Optional
from app.models.domain import Department, OperationalBedState, SensorSignalState, UserRole

class TelemetryEventSchema(BaseModel):
    schema_version: str = "1.0"
    event_id: str
    timestamp_utc: str
    department: Department
    bed_id: str
    pressure_kpa: float = Field(ge=0.0, le=50.0)
    occupied_signal: bool
    sensor_health: str = "OK"
    battery_pct: int = Field(default=100, ge=0, le=100)
    is_synthetic: bool = True

class BedStateUpdateRequest(BaseModel):
    target_state: OperationalBedState
    actor_role: UserRole
    episode_id: Optional[str] = None

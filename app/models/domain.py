from enum import Enum
from dataclasses import dataclass
from typing import Optional

class Department(str, Enum):
    ER = "ER"
    ICU = "ICU"
    GW = "GW"

class OperationalBedState(str, Enum):
    AVAILABLE = "AVAILABLE"
    OCCUPIED = "OCCUPIED"
    RESERVED = "RESERVED"
    CLEANING = "CLEANING"
    MAINTENANCE = "MAINTENANCE"

class SensorSignalState(str, Enum):
    OCCUPIED_SIGNAL = "OCCUPIED_SIGNAL"
    EMPTY_SIGNAL = "EMPTY_SIGNAL"
    SENSOR_FAULT = "SENSOR_FAULT"

class UserRole(str, Enum):
    ADMIN = "Admin"
    BED_MANAGER = "Bed Manager"
    NURSE = "Nurse"
    DOCTOR = "Doctor"
    VIEWER = "Viewer"

class AlertSeverity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"

@dataclass
class BedRecord:
    bed_id: str
    department: Department
    operational_state: OperationalBedState
    sensor_state: SensorSignalState = SensorSignalState.EMPTY_SIGNAL
    active_episode_id: Optional[str] = None
    pos_x: float = 0.0
    pos_z: float = 0.0

def build_initial_30_beds() -> dict[str, BedRecord]:
    """Initialize the canonical 30-bed OUJAI floor inventory (ER: 10, ICU: 8, GW: 12)."""
    beds: dict[str, BedRecord] = {}
    for i in range(1, 11):
        bed_id = f"ER-{i:02d}"
        beds[bed_id] = BedRecord(bed_id=bed_id, department=Department.ER, operational_state=OperationalBedState.AVAILABLE, pos_x=float(i * 2), pos_z=2.0)
    for i in range(1, 9):
        bed_id = f"ICU-{i:02d}"
        beds[bed_id] = BedRecord(bed_id=bed_id, department=Department.ICU, operational_state=OperationalBedState.AVAILABLE, pos_x=float(20 + i * 2), pos_z=2.0)
    for i in range(1, 13):
        bed_id = f"GW-{i:02d}"
        beds[bed_id] = BedRecord(bed_id=bed_id, department=Department.GW, operational_state=OperationalBedState.AVAILABLE, pos_x=float(i * 3), pos_z=20.0)
    return beds

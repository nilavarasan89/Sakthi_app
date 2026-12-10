from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict

class MaintenanceRecordCreate(BaseModel):
    machine_id: str
    fault_title: str
    action_taken: str
    replaced_parts: List[str] = Field(default_factory=list)
    technician_name: str
    downtime_minutes: int = 0
    status: str = "RESOLVED"
    technician_notes: Optional[str] = None

class MaintenanceRecordResponse(MaintenanceRecordCreate):
    id: str
    date_performed: str

    model_config = ConfigDict(from_attributes=True)


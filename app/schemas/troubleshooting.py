from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict

class TroubleshootingGuideBase(BaseModel):
    id: Optional[str] = None
    machine_id: str
    fault_code: str
    title: str
    symptom: str
    severity: str = "MEDIUM"
    root_causes: List[str] = Field(default_factory=list)
    inspection_steps: List[str] = Field(default_factory=list)
    safety_precautions: List[str] = Field(default_factory=list)
    required_spares: List[str] = Field(default_factory=list)
    source_doc_reference: Optional[str] = None

class TroubleshootingGuideResponse(BaseModel):
    id: str
    machine_id: str
    fault_code: str
    title: str
    symptom: str
    severity: str = "MEDIUM"
    root_causes: List[str] = Field(default_factory=list)
    inspection_steps: List[str] = Field(default_factory=list)
    safety_precautions: List[str] = Field(default_factory=list)
    required_spares: List[str] = Field(default_factory=list)
    source_doc_reference: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)

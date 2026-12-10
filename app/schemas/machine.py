from datetime import datetime
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field, ConfigDict

class ComponentBase(BaseModel):
    id: Optional[str] = None
    name: str
    part_number: Optional[str] = None
    specifications: Dict[str, Any] = Field(default_factory=dict)
    status: str = "GOOD"

class ComponentResponse(BaseModel):
    id: str
    machine_id: str
    name: str
    part_number: Optional[str] = None
    specifications: Dict[str, Any] = Field(default_factory=dict)
    status: str = "GOOD"
    model_config = ConfigDict(from_attributes=True)

class SparePartBase(BaseModel):
    id: Optional[str] = None
    component_id: Optional[str] = None
    name: str
    part_number: str
    category: str = "MECHANICAL"
    lead_time_days: int = 3
    in_stock_qty: int = 0
    unit_cost: float = 0.0

class SparePartResponse(BaseModel):
    id: str
    machine_id: str
    component_id: Optional[str] = None
    name: str
    part_number: str
    category: str = "MECHANICAL"
    lead_time_days: int = 3
    in_stock_qty: int = 0
    unit_cost: float = 0.0
    model_config = ConfigDict(from_attributes=True)

class MachineBase(BaseModel):
    id: Optional[str] = None # Optional: auto-generated if not entered by admin
    qr_code: Optional[str] = None
    name: str
    category: str
    manufacturer: str
    model_number: str
    serial_number: Optional[str] = None
    location_bay: Optional[str] = None
    installation_date: Optional[str] = None
    description: Optional[str] = ""
    specifications: Dict[str, Any] = Field(default_factory=dict)
    operating_limits: Dict[str, Any] = Field(default_factory=dict)
    operating_status: str = "OPERATIONAL"
    health_score: int = 95

class MachineCreate(MachineBase):
    pass

class MachineUpdate(BaseModel):
    name: Optional[str] = None
    category: Optional[str] = None
    manufacturer: Optional[str] = None
    model_number: Optional[str] = None
    serial_number: Optional[str] = None
    location_bay: Optional[str] = None
    installation_date: Optional[str] = None
    description: Optional[str] = None
    specifications: Optional[Dict[str, Any]] = None
    operating_limits: Optional[Dict[str, Any]] = None
    operating_status: Optional[str] = None
    health_score: Optional[int] = None
    is_active: Optional[bool] = None

class MachineResponse(BaseModel):
    id: str
    qr_code: str
    qr_token: str
    qr_active: bool = True
    name: str
    category: str
    manufacturer: str
    model_number: str
    serial_number: Optional[str] = None
    location_bay: Optional[str] = None
    installation_date: Optional[str] = None
    description: Optional[str] = ""
    specifications: Dict[str, Any] = Field(default_factory=dict)
    operating_limits: Dict[str, Any] = Field(default_factory=dict)
    operating_status: str = "OPERATIONAL"
    health_score: int = 95
    image_path: Optional[str] = None
    is_active: bool = True
    is_demo_data: bool = False
    created_at: datetime
    components: List[ComponentResponse] = Field(default_factory=list)
    spare_parts: List[SparePartResponse] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)

class MachineListItem(BaseModel):
    id: str
    qr_code: str
    qr_active: bool = True
    name: str
    category: str
    manufacturer: str
    model_number: str
    location_bay: Optional[str] = None
    operating_status: str
    health_score: int
    image_path: Optional[str] = None
    is_active: bool = True
    is_demo_data: bool = False

    model_config = ConfigDict(from_attributes=True)

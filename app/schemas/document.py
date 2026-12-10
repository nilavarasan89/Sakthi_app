from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict

class DocumentBase(BaseModel):
    id: str
    machine_id: str
    title: str
    category: str # SERVICE_MANUAL, WIRING_DIAGRAM, TECHNICAL_DRAWING, SPARE_PARTS_RECORD, MAINTENANCE_DOC, MACHINE_IMAGE
    version: str = "v1.0"
    is_current: bool = True
    supersedes_document_id: Optional[str] = None
    file_path: str
    file_size_bytes: int = 0
    mime_type: str = "application/pdf"
    page_count: int = 1
    is_demo_data: bool = False

class DocumentResponse(DocumentBase):
    last_updated: datetime
    model_config = ConfigDict(from_attributes=True)

class DocumentVersionUpdate(BaseModel):
    version: str
    is_current: bool = True

class DocumentChunkResponse(BaseModel):
    id: str
    document_id: str
    machine_id: str
    page_number: int
    section_header: Optional[str] = None
    content: str
    model_config = ConfigDict(from_attributes=True)

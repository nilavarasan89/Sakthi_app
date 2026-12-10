from datetime import datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, ConfigDict

class AiCitation(BaseModel):
    document_id: str
    document_title: str
    page_number: int
    section_header: Optional[str] = None
    excerpt: str

class AiAskRequest(BaseModel):
    machine_id: str
    question: str
    language: str = "en" # en, ta, hi, de, es
    session_id: Optional[str] = None
    conversation_history: List[Dict[str, str]] = Field(default_factory=list)
    image_base64: Optional[str] = None

class AiAskResponse(BaseModel):
    machine_id: str
    machine_name: str = ""
    session_id: Optional[str] = None
    question: str
    language: str
    # Structured 7-Section Industrial Guidance Format
    answer: str
    problem_understanding: str = ""
    possible_causes: List[str] = Field(default_factory=list)
    initial_inspection: List[str] = Field(default_factory=list)
    step_by_step_guidance: List[str] = Field(default_factory=list) # Troubleshooting Procedure
    safety_warnings: List[str] = Field(default_factory=list) # Safety Precautions
    citations: List[AiCitation] = Field(default_factory=list) # Reference Documents
    suggested_parts: List[str] = Field(default_factory=list) # Required Spare Parts
    is_grounded: bool = True
    llm_provider_used: str = "rag"

class SupportedLanguage(BaseModel):
    code: str
    name: str
    native_name: str
    tts_voice_available: bool = True

class ChatMessageDto(BaseModel):
    id: str
    session_id: str
    role: str
    text: str
    structured_json: Optional[Dict[str, Any]] = None
    has_image: bool = False
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)

class ChatSessionDto(BaseModel):
    id: str
    machine_id: str
    title: str
    language: str
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)

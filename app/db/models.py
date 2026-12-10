from datetime import datetime, timezone
from sqlalchemy import (
    Column, String, Integer, Text, DateTime, ForeignKey,
    Numeric, JSON, Boolean
)
from sqlalchemy.orm import relationship
from app.db.session import Base, PGVECTOR_ENABLED
from app.core.config import settings

def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)

# Use native pgvector Vector(384) when PostgreSQL + pgvector is active, JSON fallback otherwise
if settings.DATABASE_URL.startswith("postgresql") and PGVECTOR_ENABLED:
    from pgvector.sqlalchemy import Vector
    EMBEDDING_COLUMN_TYPE = Vector(384)
else:
    EMBEDDING_COLUMN_TYPE = JSON


class User(Base):
    __tablename__ = "users"

    id = Column(String(64), primary_key=True, index=True)
    username = Column(String(128), unique=True, index=True, nullable=False)
    email = Column(String(128), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(128))
    role = Column(String(32), default="technician") # admin, technician
    is_active = Column(Boolean, default=True)
    must_change_password = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utc_now)


class Machine(Base):
    __tablename__ = "machines"

    id = Column(String(64), primary_key=True, index=True)
    qr_code = Column(String(256), unique=True, index=True, nullable=False)
    qr_token = Column(String(64), unique=True, index=True, nullable=False)
    qr_active = Column(Boolean, default=True)
    name = Column(String(255), nullable=False)
    category = Column(String(100), nullable=False)
    manufacturer = Column(String(255), nullable=False)
    model_number = Column(String(100), nullable=False)
    serial_number = Column(String(100))
    location_bay = Column(String(128))
    installation_date = Column(String(32))
    description = Column(Text, default="")
    specifications = Column(JSON, default=dict)
    operating_limits = Column(JSON, default=dict)
    operating_status = Column(String(32), default="OPERATIONAL") # OPERATIONAL, WARNING, CRITICAL, OFFLINE
    health_score = Column(Integer, default=95)
    image_path = Column(String(512), nullable=True)
    is_active = Column(Boolean, default=True)
    is_demo_data = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    components = relationship("Component", back_populates="machine", cascade="all, delete-orphan")
    documents = relationship("Document", back_populates="machine", cascade="all, delete-orphan")
    chunks = relationship("DocumentChunk", back_populates="machine", cascade="all, delete-orphan")
    spare_parts = relationship("SparePart", back_populates="machine", cascade="all, delete-orphan")
    troubleshooting_guides = relationship("TroubleshootingGuide", back_populates="machine", cascade="all, delete-orphan")
    maintenance_records = relationship("MaintenanceRecord", back_populates="machine", cascade="all, delete-orphan")


class Component(Base):
    __tablename__ = "components"

    id = Column(String(64), primary_key=True, index=True)
    machine_id = Column(String(64), ForeignKey("machines.id"), nullable=False)
    name = Column(String(255), nullable=False)
    part_number = Column(String(100))
    specifications = Column(JSON, default=dict)
    status = Column(String(32), default="GOOD")

    machine = relationship("Machine", back_populates="components")
    spare_parts = relationship("SparePart", back_populates="component")


class SparePart(Base):
    __tablename__ = "spare_parts"

    id = Column(String(64), primary_key=True, index=True)
    machine_id = Column(String(64), ForeignKey("machines.id"), nullable=False)
    component_id = Column(String(64), ForeignKey("components.id"), nullable=True)
    name = Column(String(255), nullable=False)
    part_number = Column(String(100), nullable=False)
    category = Column(String(64), default="MECHANICAL")
    lead_time_days = Column(Integer, default=3)
    in_stock_qty = Column(Integer, default=0)
    unit_cost = Column(Numeric(10, 2), default=0.0)

    machine = relationship("Machine", back_populates="spare_parts")
    component = relationship("Component", back_populates="spare_parts")


class Document(Base):
    __tablename__ = "documents"

    id = Column(String(64), primary_key=True, index=True)
    machine_id = Column(String(64), ForeignKey("machines.id"), nullable=False)
    title = Column(String(255), nullable=False)
    category = Column(String(64), nullable=False) # SERVICE_MANUAL, WIRING_DIAGRAM, TECHNICAL_DRAWING, SPARE_PARTS_RECORD, MAINTENANCE_DOC, MACHINE_IMAGE
    version = Column(String(32), default="v1.0")
    is_current = Column(Boolean, default=True)
    supersedes_document_id = Column(String(64), nullable=True)
    file_path = Column(String(512), nullable=False)
    file_size_bytes = Column(Integer, default=0)
    mime_type = Column(String(100), default="application/pdf")
    page_count = Column(Integer, default=1)
    is_demo_data = Column(Boolean, default=False)
    last_updated = Column(DateTime, default=utc_now)

    machine = relationship("Machine", back_populates="documents")
    chunks = relationship("DocumentChunk", back_populates="document", cascade="all, delete-orphan")


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id = Column(String(64), primary_key=True, index=True)
    document_id = Column(String(64), ForeignKey("documents.id"), nullable=False)
    machine_id = Column(String(64), ForeignKey("machines.id"), nullable=False)
    page_number = Column(Integer, default=1)
    section_header = Column(String(255))
    content = Column(Text, nullable=False)
    embedding = Column(EMBEDDING_COLUMN_TYPE, nullable=True)
    chunk_metadata = Column(JSON, default=dict)

    document = relationship("Document", back_populates="chunks")
    machine = relationship("Machine", back_populates="chunks")


class TroubleshootingGuide(Base):
    __tablename__ = "troubleshooting_guides"

    id = Column(String(64), primary_key=True, index=True)
    machine_id = Column(String(64), ForeignKey("machines.id"), nullable=False)
    fault_code = Column(String(64), nullable=False)
    title = Column(String(255), nullable=False)
    symptom = Column(Text, nullable=False)
    severity = Column(String(32), default="MEDIUM")
    root_causes = Column(JSON, default=list)
    inspection_steps = Column(JSON, default=list)
    safety_precautions = Column(JSON, default=list)
    required_spares = Column(JSON, default=list)
    source_doc_reference = Column(String(255))

    machine = relationship("Machine", back_populates="troubleshooting_guides")


class MaintenanceRecord(Base):
    __tablename__ = "maintenance_records"

    id = Column(String(64), primary_key=True, index=True)
    machine_id = Column(String(64), ForeignKey("machines.id"), nullable=False)
    fault_title = Column(String(255), nullable=False)
    action_taken = Column(Text, nullable=False)
    replaced_parts = Column(JSON, default=list)
    technician_name = Column(String(128), nullable=False)
    date_performed = Column(DateTime, default=utc_now)
    downtime_minutes = Column(Integer, default=0)
    status = Column(String(32), default="RESOLVED")
    technician_notes = Column(Text)

    machine = relationship("Machine", back_populates="maintenance_records")


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    id = Column(String(64), primary_key=True, index=True)
    machine_id = Column(String(64), ForeignKey("machines.id"), nullable=False)
    user_id = Column(String(64), ForeignKey("users.id"), nullable=True)
    title = Column(String(255), default="Maintenance Consultation")
    language = Column(String(16), default="en")
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    messages = relationship("ChatMessageRecord", back_populates="session", cascade="all, delete-orphan")


class ChatMessageRecord(Base):
    __tablename__ = "chat_messages"

    id = Column(String(64), primary_key=True, index=True)
    session_id = Column(String(64), ForeignKey("chat_sessions.id"), nullable=False)
    role = Column(String(16), nullable=False) # user, assistant
    text = Column(Text, nullable=False)
    structured_json = Column(JSON, nullable=True)
    has_image = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utc_now)

    session = relationship("ChatSession", back_populates="messages")

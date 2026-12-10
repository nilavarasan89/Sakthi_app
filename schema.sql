-- MECHASTRA PostgreSQL + pgvector Production Database Schema

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS users (
    id VARCHAR(64) PRIMARY KEY,
    username VARCHAR(128) UNIQUE NOT NULL,
    email VARCHAR(128) UNIQUE NOT NULL,
    hashed_password VARCHAR(255) NOT NULL,
    full_name VARCHAR(128),
    role VARCHAR(32) DEFAULT 'technician',
    is_active BOOLEAN DEFAULT TRUE,
    must_change_password BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS machines (
    id VARCHAR(64) PRIMARY KEY,
    qr_code VARCHAR(256) UNIQUE NOT NULL,
    qr_token VARCHAR(64) UNIQUE NOT NULL,
    qr_active BOOLEAN DEFAULT TRUE,
    name VARCHAR(255) NOT NULL,
    category VARCHAR(100) NOT NULL,
    manufacturer VARCHAR(255) NOT NULL,
    model_number VARCHAR(100) NOT NULL,
    serial_number VARCHAR(100),
    location_bay VARCHAR(128),
    installation_date VARCHAR(32),
    description TEXT DEFAULT '',
    specifications JSONB DEFAULT '{}'::jsonb,
    operating_limits JSONB DEFAULT '{}'::jsonb,
    operating_status VARCHAR(32) DEFAULT 'OPERATIONAL',
    health_score INTEGER DEFAULT 95,
    image_path VARCHAR(512),
    is_active BOOLEAN DEFAULT TRUE,
    is_demo_data BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS components (
    id VARCHAR(64) PRIMARY KEY,
    machine_id VARCHAR(64) NOT NULL REFERENCES machines(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    part_number VARCHAR(100),
    specifications JSONB DEFAULT '{}'::jsonb,
    status VARCHAR(32) DEFAULT 'GOOD'
);

CREATE TABLE IF NOT EXISTS spare_parts (
    id VARCHAR(64) PRIMARY KEY,
    machine_id VARCHAR(64) NOT NULL REFERENCES machines(id) ON DELETE CASCADE,
    component_id VARCHAR(64) REFERENCES components(id) ON DELETE SET NULL,
    name VARCHAR(255) NOT NULL,
    part_number VARCHAR(100) NOT NULL,
    category VARCHAR(64) DEFAULT 'MECHANICAL',
    lead_time_days INTEGER DEFAULT 3,
    in_stock_qty INTEGER DEFAULT 0,
    unit_cost NUMERIC(10, 2) DEFAULT 0.00
);

CREATE TABLE IF NOT EXISTS documents (
    id VARCHAR(64) PRIMARY KEY,
    machine_id VARCHAR(64) NOT NULL REFERENCES machines(id) ON DELETE CASCADE,
    title VARCHAR(255) NOT NULL,
    category VARCHAR(64) NOT NULL,
    version VARCHAR(32) DEFAULT 'v1.0',
    is_current BOOLEAN DEFAULT TRUE,
    supersedes_document_id VARCHAR(64),
    file_path VARCHAR(512) NOT NULL,
    file_size_bytes INTEGER DEFAULT 0,
    mime_type VARCHAR(100) DEFAULT 'application/pdf',
    page_count INTEGER DEFAULT 1,
    is_demo_data BOOLEAN DEFAULT FALSE,
    last_updated TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS document_chunks (
    id VARCHAR(64) PRIMARY KEY,
    document_id VARCHAR(64) NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    machine_id VARCHAR(64) NOT NULL REFERENCES machines(id) ON DELETE CASCADE,
    page_number INTEGER DEFAULT 1,
    section_header VARCHAR(255),
    content TEXT NOT NULL,
    embedding VECTOR(384),
    chunk_metadata JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_document_chunks_embedding
    ON document_chunks USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

CREATE TABLE IF NOT EXISTS troubleshooting_guides (
    id VARCHAR(64) PRIMARY KEY,
    machine_id VARCHAR(64) NOT NULL REFERENCES machines(id) ON DELETE CASCADE,
    fault_code VARCHAR(64) NOT NULL,
    title VARCHAR(255) NOT NULL,
    symptom TEXT NOT NULL,
    severity VARCHAR(32) DEFAULT 'MEDIUM',
    root_causes JSONB DEFAULT '[]'::jsonb,
    inspection_steps JSONB DEFAULT '[]'::jsonb,
    safety_precautions JSONB DEFAULT '[]'::jsonb,
    required_spares JSONB DEFAULT '[]'::jsonb,
    source_doc_reference VARCHAR(255)
);

CREATE TABLE IF NOT EXISTS maintenance_records (
    id VARCHAR(64) PRIMARY KEY,
    machine_id VARCHAR(64) NOT NULL REFERENCES machines(id) ON DELETE CASCADE,
    fault_title VARCHAR(255) NOT NULL,
    action_taken TEXT NOT NULL,
    replaced_parts JSONB DEFAULT '[]'::jsonb,
    technician_name VARCHAR(128) NOT NULL,
    date_performed TIMESTAMP DEFAULT NOW(),
    downtime_minutes INTEGER DEFAULT 0,
    status VARCHAR(32) DEFAULT 'RESOLVED',
    technician_notes TEXT
);

CREATE TABLE IF NOT EXISTS chat_sessions (
    id VARCHAR(64) PRIMARY KEY,
    machine_id VARCHAR(64) NOT NULL REFERENCES machines(id) ON DELETE CASCADE,
    user_id VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
    title VARCHAR(255) DEFAULT 'Maintenance Consultation',
    language VARCHAR(16) DEFAULT 'en',
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id VARCHAR(64) PRIMARY KEY,
    session_id VARCHAR(64) NOT NULL REFERENCES chat_sessions.id ON DELETE CASCADE,
    role VARCHAR(16) NOT NULL,
    text TEXT NOT NULL,
    structured_json JSONB,
    has_image BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT NOW()
);


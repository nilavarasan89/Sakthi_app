import os
import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import require_admin
from app.db.session import get_db
from app.db.models import Document, Machine, User
from app.schemas.document import DocumentResponse, DocumentVersionUpdate
from app.services.document_processor import document_processor

router = APIRouter(prefix="/documents", tags=["Documents"])

ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".txt", ".md"}


@router.get("/machine/{machine_id}", response_model=List[DocumentResponse])
def list_machine_documents(
    machine_id: str,
    category: Optional[str] = Query(None),
    current_only: bool = Query(True),
    db: Session = Depends(get_db)
):
    query = db.query(Document).filter(Document.machine_id == machine_id)
    if current_only:
        query = query.filter(Document.is_current == True)
    if category:
        query = query.filter(Document.category == category)
    return query.order_by(Document.last_updated.desc()).all()


@router.get("/{document_id}/download")
def download_document(
    document_id: str,
    db: Session = Depends(get_db)
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    # Resolve stored path cleanly
    candidate_path = doc.file_path
    if not os.path.exists(candidate_path):
        candidate_path = str(settings.DOCUMENTS_DIR / os.path.basename(doc.file_path))

    if not os.path.exists(candidate_path):
        raise HTTPException(
            status_code=404,
            detail=f"Document file for '{doc.title}' ({doc.version}) is missing from server storage."
        )

    return FileResponse(
        path=candidate_path,
        filename=os.path.basename(candidate_path),
        media_type=doc.mime_type or "application/pdf"
    )


@router.post("/upload", response_model=DocumentResponse)
async def upload_document(
    machine_id: str = Form(...),
    title: str = Form(...),
    category: str = Form(...),
    version: str = Form("v1.0"),
    file: UploadFile = File(...),
    extracted_text: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin)
):
    machine = db.query(Machine).filter(Machine.id == machine_id).first()
    if not machine:
        raise HTTPException(status_code=404, detail=f"Machine {machine_id} does not exist")

    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Supported types: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
        )

    doc_id = f"DOC-{uuid.uuid4().hex[:8].upper()}"
    safe_name = os.path.basename(file.filename or f"{doc_id}{ext}")
    filename = f"{doc_id}_{safe_name}"

    target_dir = settings.IMAGES_DIR if category.upper() == "MACHINE_IMAGE" else settings.DOCUMENTS_DIR
    save_path = target_dir / filename

    content = await file.read()
    with open(save_path, "wb") as f:
        f.write(content)

    # Mark previous active version of same category + title as superseded (is_current=False)
    previous = db.query(Document).filter(
        Document.machine_id == machine_id,
        Document.category == category,
        Document.title == title,
        Document.is_current == True
    ).first()
    supersedes_id = previous.id if previous else None
    if previous:
        previous.is_current = False

    if category.upper() == "MACHINE_IMAGE":
        machine.image_path = str(save_path)

    doc = Document(
        id=doc_id,
        machine_id=machine_id,
        title=title.strip(),
        category=category.upper(),
        version=version.strip(),
        is_current=True,
        supersedes_document_id=supersedes_id,
        file_path=str(save_path),
        file_size_bytes=len(content),
        mime_type=file.content_type or ("image/jpeg" if ext in (".jpg", ".jpeg", ".png", ".webp") else "application/pdf"),
        page_count=1,
        is_demo_data=False
    )
    db.add(doc)
    db.flush()

    # Extract readable text page-by-page from PDF/text and generate vector embeddings
    fallback = extracted_text or f"{title}. Technical asset documentation for {machine.name} ({machine.model_number})."
    page_count, chunks = document_processor.process_file_into_chunks(
        document_id=doc.id,
        machine_id=machine_id,
        file_path=str(save_path),
        title=title,
        fallback_text=fallback if category.upper() != "MACHINE_IMAGE" else ""
    )
    doc.page_count = page_count

    for chk in chunks:
        db.add(chk)

    db.commit()
    db.refresh(doc)
    return doc


@router.patch("/{document_id}/version", response_model=DocumentResponse)
def update_document_version(
    document_id: str,
    upd: DocumentVersionUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin)
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    doc.version = upd.version.strip()
    doc.is_current = upd.is_current
    db.commit()
    db.refresh(doc)
    return doc

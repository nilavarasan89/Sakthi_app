import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.security import get_optional_current_user
from app.db.session import get_db
from app.db.models import ChatSession, ChatMessageRecord, Machine, User
from app.schemas.ai import (
    AiAskRequest, AiAskResponse, SupportedLanguage,
    ChatSessionDto, ChatMessageDto
)
from app.services.rag_engine import rag_engine
from app.services.multilingual_service import multilingual_service
from app.services.knowledge_graph import knowledge_graph

router = APIRouter(prefix="/ai", tags=["AI Maintenance Assistant"])


@router.post("/ask", response_model=AiAskResponse)
def ask_ai_assistant(
    request: AiAskRequest,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_current_user)
):
    user_id = current_user.id if current_user else None
    return rag_engine.answer_question(db=db, request=request, user_id=user_id)


@router.get("/languages", response_model=List[SupportedLanguage])
def get_supported_languages():
    return multilingual_service.get_supported_languages()


@router.get("/sessions/{machine_id}", response_model=List[ChatSessionDto])
def list_chat_sessions(
    machine_id: str,
    db: Session = Depends(get_db)
):
    return (
        db.query(ChatSession)
        .filter(ChatSession.machine_id == machine_id)
        .order_by(ChatSession.updated_at.desc())
        .all()
    )


@router.post("/sessions", response_model=ChatSessionDto)
def create_chat_session(
    machine_id: str,
    title: str = "New Consultation",
    language: str = "en",
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_current_user)
):
    machine = db.query(Machine).filter(Machine.id == machine_id, Machine.is_active == True).first()
    if not machine:
        raise HTTPException(status_code=404, detail="Machine not found.")

    session = ChatSession(
        id=f"SES-{uuid.uuid4().hex[:10].upper()}",
        machine_id=machine_id,
        user_id=current_user.id if current_user else None,
        title=title,
        language=language
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


@router.get("/sessions/messages/{session_id}", response_model=List[ChatMessageDto])
def get_session_messages(
    session_id: str,
    db: Session = Depends(get_db)
):
    return (
        db.query(ChatMessageRecord)
        .filter(ChatMessageRecord.session_id == session_id)
        .order_by(ChatMessageRecord.created_at.asc())
        .all()
    )


@router.delete("/sessions/{session_id}")
def clear_chat_session(
    session_id: str,
    db: Session = Depends(get_db)
):
    session = db.query(ChatSession).filter(ChatSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    db.delete(session)
    db.commit()
    return {"status": "CLEARED", "session_id": session_id}


@router.get("/knowledge-graph/{machine_id}")
def get_machine_knowledge_graph(machine_id: str):
    return knowledge_graph.get_machine_subgraph(machine_id)

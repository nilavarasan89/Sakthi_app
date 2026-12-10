import uuid
from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.security import require_admin
from app.db.session import get_db
from app.db.models import TroubleshootingGuide, Machine, User
from app.schemas.troubleshooting import TroubleshootingGuideResponse, TroubleshootingGuideBase
from app.services.knowledge_graph import knowledge_graph

router = APIRouter(prefix="/troubleshooting", tags=["Troubleshooting Guides"])


@router.get("/machine/{machine_id}", response_model=List[TroubleshootingGuideResponse])
def get_troubleshooting_guides_for_machine(
    machine_id: str,
    db: Session = Depends(get_db)
):
    return db.query(TroubleshootingGuide).filter(TroubleshootingGuide.machine_id == machine_id).all()


@router.get("/{guide_id}", response_model=TroubleshootingGuideResponse)
def get_troubleshooting_guide_by_id(
    guide_id: str,
    db: Session = Depends(get_db)
):
    guide = db.query(TroubleshootingGuide).filter(TroubleshootingGuide.id == guide_id).first()
    if not guide:
        raise HTTPException(status_code=404, detail="Troubleshooting guide not found")
    return guide


@router.post("", response_model=TroubleshootingGuideResponse)
def create_troubleshooting_guide(
    guide_in: TroubleshootingGuideBase,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin)
):
    machine = db.query(Machine).filter(Machine.id == guide_in.machine_id).first()
    if not machine:
        raise HTTPException(status_code=404, detail="Machine not found.")

    tg = TroubleshootingGuide(
        id=guide_in.id or f"TG-{uuid.uuid4().hex[:8].upper()}",
        machine_id=guide_in.machine_id,
        fault_code=guide_in.fault_code,
        title=guide_in.title,
        symptom=guide_in.symptom,
        severity=guide_in.severity,
        root_causes=guide_in.root_causes,
        inspection_steps=guide_in.inspection_steps,
        safety_precautions=guide_in.safety_precautions,
        required_spares=guide_in.required_spares,
        source_doc_reference=guide_in.source_doc_reference
    )
    db.add(tg)
    db.commit()
    db.refresh(tg)

    knowledge_graph.add_node(tg.id, tg.title, "Fault", {
        "fault_code": tg.fault_code,
        "symptom": tg.symptom,
        "severity": tg.severity
    })
    knowledge_graph.add_edge(machine.id, tg.id, "EXHIBITS_FAULT")
    return tg

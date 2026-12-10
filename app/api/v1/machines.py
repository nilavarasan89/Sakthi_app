import os
import random
import uuid
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import parse_qs, urlparse
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import require_admin
from app.db.session import get_db
from app.db.models import Machine, Component, SparePart, User
from app.schemas.machine import (
    MachineResponse, MachineListItem, MachineCreate, MachineUpdate,
    ComponentBase, ComponentResponse, SparePartBase, SparePartResponse
)
from app.services.knowledge_graph import knowledge_graph
from app.services.qr_service import generate_qr_token, build_qr_payload, generate_machine_qr_png

router = APIRouter(prefix="/machines", tags=["Machines"])


@router.get("", response_model=List[MachineListItem])
def list_machines(
    q: Optional[str] = Query(None, description="Search by ID, name, manufacturer, model or bay"),
    category: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    include_inactive: bool = Query(False),
    db: Session = Depends(get_db)
):
    query = db.query(Machine)
    if not include_inactive:
        query = query.filter(Machine.is_active == True)
    if category:
        query = query.filter(Machine.category == category)
    if status:
        query = query.filter(Machine.operating_status == status)
    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Machine.id.ilike(term),
                Machine.name.ilike(term),
                Machine.manufacturer.ilike(term),
                Machine.model_number.ilike(term),
                Machine.category.ilike(term),
                Machine.location_bay.ilike(term)
            )
        )
    return query.order_by(Machine.created_at.desc()).all()


def _resolve_machine_from_qr_payload(raw_payload: str, query_token: Optional[str], db: Session) -> Machine:
    raw = raw_payload.strip()
    token_from_qr: Optional[str] = query_token
    extracted_id: Optional[str] = None

    if raw.startswith("mechastra://"):
        parsed = urlparse(raw)
        path_parts = [p for p in parsed.path.split("/") if p]
        extracted_id = path_parts[-1] if path_parts else parsed.netloc
        qs = parse_qs(parsed.query)
        if not token_from_qr:
            token_from_qr = qs.get("token", [None])[0]
    elif ":" in raw:
        extracted_id = raw.split(":")[-1].split("?")[0]
    else:
        if "?token=" in raw:
            extracted_id, tok = raw.split("?token=", 1)
            token_from_qr = token_from_qr or tok
        else:
            extracted_id = raw

    machine = db.query(Machine).filter(
        or_(Machine.qr_code == raw, Machine.id == extracted_id)
    ).first()

    if not machine:
        raise HTTPException(
            status_code=404,
            detail=f"Invalid or unregistered machine QR code ('{raw}'). Asset not found."
        )
    if not machine.is_active:
        raise HTTPException(
            status_code=404,
            detail=f"Machine '{machine.id}' has been deleted or deactivated."
        )
    if not machine.qr_active:
        raise HTTPException(
            status_code=403,
            detail=f"QR tag for machine '{machine.id}' has been deactivated by an Administrator."
        )
    if token_from_qr and machine.qr_token and token_from_qr != machine.qr_token:
        raise HTTPException(
            status_code=403,
            detail=f"This QR code for '{machine.id}' was revoked/regenerated. Scan the updated QR tag."
        )

    return machine


@router.get("/qr/{qr_code:path}", response_model=MachineResponse)
def get_machine_by_qr(
    qr_code: str,
    token: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    return _resolve_machine_from_qr_payload(qr_code, token, db)


@router.post("/qr/verify", response_model=MachineResponse)
def verify_machine_qr_body(
    payload: dict,
    db: Session = Depends(get_db)
):
    raw_qr = str(payload.get("qr_code", "")).strip()
    if not raw_qr:
        raise HTTPException(status_code=400, detail="Empty QR payload.")
    return _resolve_machine_from_qr_payload(raw_qr, None, db)


@router.get("/{machine_id}", response_model=MachineResponse)
def get_machine_by_id(
    machine_id: str,
    db: Session = Depends(get_db)
):
    machine = db.query(Machine).filter(Machine.id == machine_id).first()
    if not machine or not machine.is_active:
        raise HTTPException(status_code=404, detail=f"Machine with ID '{machine_id}' was not found or deactivated.")
    return machine


@router.get("/{machine_id}/qr-image")
def get_machine_qr_image(
    machine_id: str,
    db: Session = Depends(get_db)
):
    machine = db.query(Machine).filter(Machine.id == machine_id).first()
    if not machine:
        raise HTTPException(status_code=404, detail="Machine not found.")

    png_bytes = generate_machine_qr_png(
        machine_id=machine.id,
        qr_payload=machine.qr_code,
        machine_name=machine.name,
        manufacturer=machine.manufacturer,
        model_number=machine.model_number
    )
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Content-Disposition": f'inline; filename="{machine.id}_QR.png"'}
    )


@router.get("/{machine_id}/image")
def get_machine_image(
    machine_id: str,
    db: Session = Depends(get_db)
):
    machine = db.query(Machine).filter(Machine.id == machine_id).first()
    if not machine or not machine.image_path or not os.path.exists(machine.image_path):
        raise HTTPException(status_code=404, detail="Machine image not uploaded.")
    return FileResponse(machine.image_path)


@router.get("/{machine_id}/telemetry")
def get_machine_telemetry(
    machine_id: str,
    db: Session = Depends(get_db)
):
    machine = db.query(Machine).filter(Machine.id == machine_id, Machine.is_active == True).first()
    if not machine:
        raise HTTPException(status_code=404, detail="Machine not found")

    if "CNC" in machine.id.upper() or "MILL" in machine.category.upper():
        rpm = random.randint(9800, 11850)
        temp_c = round(random.uniform(48.5, 54.0), 1)
        vibration_rms = round(random.uniform(1.1, 1.45), 2)
        coolant_flow = round(random.uniform(3.4, 4.2), 1)
        pressure_bar = round(random.uniform(4.7, 4.95), 2)
        current_amp = round(random.uniform(21.0, 24.5), 1)
        status = "NORMAL" if temp_c < 65.0 and vibration_rms < 1.8 else "WARNING"
    elif "HYD" in machine.id.upper() or "PRESS" in machine.category.upper():
        rpm = 0
        temp_c = round(random.uniform(42.0, 46.8), 1)
        vibration_rms = round(random.uniform(0.6, 0.9), 2)
        coolant_flow = 0.0
        pressure_bar = round(random.uniform(280.0, 305.0), 1)
        current_amp = round(random.uniform(62.0, 71.0), 1)
        status = "NORMAL" if pressure_bar < 320.0 else "WARNING"
    else:
        rpm = random.randint(1420, 1480)
        temp_c = round(random.uniform(38.0, 44.5), 1)
        vibration_rms = round(random.uniform(0.5, 0.95), 2)
        coolant_flow = round(random.uniform(320.0, 380.0), 1)
        pressure_bar = round(random.uniform(4.8, 5.4), 1)
        current_amp = round(random.uniform(16.0, 20.2), 1)
        status = "NORMAL"

    return {
        "machine_id": machine.id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "readings": {
            "spindle_rpm": rpm,
            "operating_temp_celsius": temp_c,
            "vibration_rms_mms": vibration_rms,
            "coolant_flow_lmin": coolant_flow,
            "line_pressure_bar": pressure_bar,
            "current_draw_amps": current_amp
        },
        "limits": machine.operating_limits
    }


@router.post("", response_model=MachineResponse)
def register_machine(
    machine_in: MachineCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin)
):
    machine_id = (machine_in.id or "").strip().upper()
    if not machine_id:
        machine_id = f"MCH-{uuid.uuid4().hex[:6].upper()}"

    existing = db.query(Machine).filter(Machine.id == machine_id).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Machine ID '{machine_id}' already registered.")

    token = generate_qr_token()
    qr_payload = (machine_in.qr_code or "").strip() or build_qr_payload(machine_id, token)

    machine = Machine(
        id=machine_id,
        qr_code=qr_payload,
        qr_token=token,
        qr_active=True,
        name=machine_in.name.strip(),
        category=machine_in.category.strip(),
        manufacturer=machine_in.manufacturer.strip(),
        model_number=machine_in.model_number.strip(),
        serial_number=machine_in.serial_number,
        location_bay=machine_in.location_bay,
        installation_date=machine_in.installation_date,
        description=machine_in.description or "",
        specifications=machine_in.specifications,
        operating_limits=machine_in.operating_limits,
        operating_status=machine_in.operating_status,
        health_score=machine_in.health_score,
        is_active=True,
        is_demo_data=False
    )
    db.add(machine)
    db.commit()
    db.refresh(machine)

    generate_machine_qr_png(
        machine_id=machine.id,
        qr_payload=machine.qr_code,
        machine_name=machine.name,
        manufacturer=machine.manufacturer,
        model_number=machine.model_number
    )

    knowledge_graph.add_node(machine.id, machine.name, "Machine", {
        "category": machine.category,
        "manufacturer": machine.manufacturer
    })

    return machine


@router.put("/{machine_id}", response_model=MachineResponse)
def update_machine(
    machine_id: str,
    machine_upd: MachineUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin)
):
    machine = db.query(Machine).filter(Machine.id == machine_id).first()
    if not machine:
        raise HTTPException(status_code=404, detail="Machine not found.")

    for field, value in machine_upd.model_dump(exclude_unset=True).items():
        setattr(machine, field, value)

    db.commit()
    db.refresh(machine)

    knowledge_graph.add_node(machine.id, machine.name, "Machine", {
        "category": machine.category,
        "manufacturer": machine.manufacturer
    })
    return machine


@router.post("/{machine_id}/qr/regenerate", response_model=MachineResponse)
def regenerate_machine_qr(
    machine_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin)
):
    machine = db.query(Machine).filter(Machine.id == machine_id).first()
    if not machine:
        raise HTTPException(status_code=404, detail="Machine not found.")

    new_token = generate_qr_token()
    machine.qr_token = new_token
    machine.qr_code = build_qr_payload(machine.id, new_token)
    machine.qr_active = True
    db.commit()
    db.refresh(machine)

    generate_machine_qr_png(
        machine_id=machine.id,
        qr_payload=machine.qr_code,
        machine_name=machine.name,
        manufacturer=machine.manufacturer,
        model_number=machine.model_number
    )
    return machine


@router.post("/{machine_id}/qr/deactivate", response_model=MachineResponse)
def deactivate_machine_qr(
    machine_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin)
):
    machine = db.query(Machine).filter(Machine.id == machine_id).first()
    if not machine:
        raise HTTPException(status_code=404, detail="Machine not found.")

    machine.qr_active = False
    db.commit()
    db.refresh(machine)
    return machine


@router.post("/{machine_id}/deactivate")
def deactivate_machine(
    machine_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin)
):
    machine = db.query(Machine).filter(Machine.id == machine_id).first()
    if not machine:
        raise HTTPException(status_code=404, detail="Machine not found.")
    machine.is_active = False
    machine.qr_active = False
    db.commit()
    return {"status": "DEACTIVATED", "machine_id": machine_id}


@router.delete("/{machine_id}")
def delete_machine(
    machine_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin)
):
    machine = db.query(Machine).filter(Machine.id == machine_id).first()
    if not machine:
        raise HTTPException(status_code=404, detail="Machine not found.")
    db.delete(machine)
    db.commit()
    return {"status": "DELETED", "machine_id": machine_id}


@router.post("/{machine_id}/components", response_model=ComponentResponse)
def add_component(
    machine_id: str,
    comp_in: ComponentBase,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin)
):
    machine = db.query(Machine).filter(Machine.id == machine_id).first()
    if not machine:
        raise HTTPException(status_code=404, detail="Machine not found.")
    comp = Component(
        id=comp_in.id or f"CMP-{uuid.uuid4().hex[:8].upper()}",
        machine_id=machine_id,
        name=comp_in.name,
        part_number=comp_in.part_number,
        specifications=comp_in.specifications,
        status=comp_in.status
    )
    db.add(comp)
    db.commit()
    db.refresh(comp)
    knowledge_graph.add_node(comp.id, comp.name, "Component", {"part_number": comp.part_number})
    knowledge_graph.add_edge(machine_id, comp.id, "HAS_COMPONENT")
    return comp


@router.get("/{machine_id}/spare-parts", response_model=List[SparePartResponse])
def list_spare_parts(
    machine_id: str,
    db: Session = Depends(get_db)
):
    return db.query(SparePart).filter(SparePart.machine_id == machine_id).all()


@router.post("/{machine_id}/spare-parts", response_model=SparePartResponse)
def add_spare_part(
    machine_id: str,
    part_in: SparePartBase,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin)
):
    machine = db.query(Machine).filter(Machine.id == machine_id).first()
    if not machine:
        raise HTTPException(status_code=404, detail="Machine not found.")
    sp = SparePart(
        id=part_in.id or f"SP-{uuid.uuid4().hex[:8].upper()}",
        machine_id=machine_id,
        component_id=part_in.component_id,
        name=part_in.name,
        part_number=part_in.part_number,
        category=part_in.category,
        lead_time_days=part_in.lead_time_days,
        in_stock_qty=part_in.in_stock_qty,
        unit_cost=part_in.unit_cost
    )
    db.add(sp)
    db.commit()
    db.refresh(sp)
    knowledge_graph.add_node(sp.id, sp.name, "SparePart", {"part_number": sp.part_number, "in_stock": sp.in_stock_qty})
    if part_in.component_id:
        knowledge_graph.add_edge(part_in.component_id, sp.id, "REQUIRES_PART")
    return sp

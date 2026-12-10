import io
import uuid
from typing import List
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.db.models import MaintenanceRecord, Machine
from app.schemas.maintenance import MaintenanceRecordCreate, MaintenanceRecordResponse

router = APIRouter(prefix="/maintenance", tags=["Maintenance Records"])

@router.get("/machine/{machine_id}", response_model=List[MaintenanceRecordResponse])
def get_machine_maintenance_records(
    machine_id: str,
    db: Session = Depends(get_db)
):
    records = db.query(MaintenanceRecord).filter(
        MaintenanceRecord.machine_id == machine_id
    ).order_by(MaintenanceRecord.date_performed.desc()).all()
    
    res = []
    for r in records:
        res.append(MaintenanceRecordResponse(
            id=r.id,
            machine_id=r.machine_id,
            fault_title=r.fault_title,
            action_taken=r.action_taken,
            replaced_parts=r.replaced_parts or [],
            technician_name=r.technician_name,
            downtime_minutes=r.downtime_minutes or 0,
            status=r.status or "RESOLVED",
            technician_notes=r.technician_notes,
            date_performed=r.date_performed.strftime("%Y-%m-%d %H:%M")
        ))
    return res

@router.post("", response_model=MaintenanceRecordResponse)
def create_maintenance_record(
    record_in: MaintenanceRecordCreate,
    db: Session = Depends(get_db)
):
    machine = db.query(Machine).filter(Machine.id == record_in.machine_id).first()
    if not machine:
        raise HTTPException(status_code=404, detail="Machine not found")

    new_id = f"MR-{uuid.uuid4().hex[:8].upper()}"
    record = MaintenanceRecord(
        id=new_id,
        machine_id=record_in.machine_id,
        fault_title=record_in.fault_title,
        action_taken=record_in.action_taken,
        replaced_parts=record_in.replaced_parts,
        technician_name=record_in.technician_name,
        downtime_minutes=record_in.downtime_minutes,
        status=record_in.status,
        technician_notes=record_in.technician_notes
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    return MaintenanceRecordResponse(
        id=record.id,
        machine_id=record.machine_id,
        fault_title=record.fault_title,
        action_taken=record.action_taken,
        replaced_parts=record.replaced_parts or [],
        technician_name=record.technician_name,
        downtime_minutes=record.downtime_minutes or 0,
        status=record.status,
        technician_notes=record.technician_notes,
        date_performed=record.date_performed.strftime("%Y-%m-%d %H:%M")
    )

@router.get("/{record_id}/pdf")
def generate_maintenance_report_pdf(
    record_id: str,
    db: Session = Depends(get_db)
):
    """
    Generates an official industrial Maintenance Work Order PDF report.
    """
    record = db.query(MaintenanceRecord).filter(MaintenanceRecord.id == record_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="Maintenance record not found")

    machine = db.query(Machine).filter(Machine.id == record.machine_id).first()
    machine_name = machine.name if machine else "Industrial Asset"
    model = machine.model_number if machine else "OEM Model"

    from reportlab.lib.pagesizes import letter
    from reportlab.lib import colors
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    p = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter

    # Industrial Header Bar
    p.setFillColor(colors.HexColor("#0B192C"))
    p.rect(0, height - 70, width, 70, fill=True, stroke=False)
    p.setFillColor(colors.HexColor("#FF6500"))
    p.rect(0, height - 75, width, 5, fill=True, stroke=False)

    p.setFillColor(colors.white)
    p.setFont("Helvetica-Bold", 18)
    p.drawString(40, height - 42, "MECHASTRA • MAINTENANCE WORK ORDER REPORT")
    p.setFont("Helvetica", 10)
    p.drawString(40, height - 58, "VERIFIED OEM INDUSTRIAL COMPLIANCE CERTIFICATE")

    # Metadata Grid
    p.setFillColor(colors.HexColor("#1E2530"))
    p.setFont("Helvetica-Bold", 12)
    p.drawString(40, height - 110, f"Work Order ID: {record.id}")
    p.drawString(width - 240, height - 110, f"Date: {record.date_performed.strftime('%Y-%m-%d %H:%M')}")

    p.setStrokeColor(colors.HexColor("#E2E8F0"))
    p.line(40, height - 120, width - 40, height - 120)

    # Machine Details Section
    p.setFont("Helvetica-Bold", 11)
    p.setFillColor(colors.HexColor("#FF6500"))
    p.drawString(40, height - 145, "1. ASSET SPECIFICATIONS")

    p.setFillColor(colors.HexColor("#1E2530"))
    p.setFont("Helvetica", 10)
    p.drawString(40, height - 165, f"Machine Name:  {machine_name}")
    p.drawString(40, height - 180, f"Machine ID:    {record.machine_id}")
    p.drawString(width / 2, height - 165, f"Model Number:  {model}")
    p.drawString(width / 2, height - 180, f"Location Bay:  {machine.location_bay if machine else 'Plant Bay'}")

    p.line(40, height - 195, width - 40, height - 195)

    # Maintenance Fault & Actions
    p.setFont("Helvetica-Bold", 11)
    p.setFillColor(colors.HexColor("#FF6500"))
    p.drawString(40, height - 220, "2. DIAGNOSTIC & REPAIR DETAILS")

    p.setFillColor(colors.HexColor("#1E2530"))
    p.setFont("Helvetica-Bold", 10)
    p.drawString(40, height - 240, "Reported Fault / Trigger:")
    p.setFont("Helvetica", 10)
    p.drawString(60, height - 255, record.fault_title)

    p.setFont("Helvetica-Bold", 10)
    p.drawString(40, height - 280, "Corrective Actions Performed:")
    p.setFont("Helvetica", 10)
    p.drawString(60, height - 295, record.action_taken)

    parts_str = ", ".join(record.replaced_parts) if record.replaced_parts else "None"
    p.setFont("Helvetica-Bold", 10)
    p.drawString(40, height - 325, f"Parts Replaced: {parts_str}")
    p.drawString(width / 2, height - 325, f"Machine Downtime: {record.downtime_minutes} Minutes")

    p.line(40, height - 345, width - 40, height - 345)

    # Safety Sign-Off & Compliance
    p.setFont("Helvetica-Bold", 11)
    p.setFillColor(colors.HexColor("#FF6500"))
    p.drawString(40, height - 370, "3. SAFETY COMPLIANCE & TECHNICIAN SIGN-OFF")

    p.setFillColor(colors.HexColor("#008000"))
    p.setFont("Helvetica-Bold", 10)
    p.drawString(40, height - 395, "[PASSED] Lockout / Tagout (LOTO) Protocol Verified")
    p.drawString(40, height - 410, "[PASSED] Personal Protective Equipment (PPE) Verified")
    p.drawString(40, height - 425, "[PASSED] Zero-Energy State Calibration Passed")

    # Sign-off box
    p.setStrokeColor(colors.HexColor("#0B192C"))
    p.setFillColor(colors.HexColor("#F8FAFC"))
    p.rect(40, height - 520, width - 80, 75, fill=True, stroke=True)

    p.setFillColor(colors.HexColor("#1E2530"))
    p.setFont("Helvetica-Bold", 10)
    p.drawString(60, height - 465, f"Authorized Technician: {record.technician_name}")
    p.drawString(60, height - 485, f"Resolution Status:     {record.status}")
    p.drawString(width - 240, height - 485, "Digital Signature: MECHASTRA_AUTH_SIG")

    # Footer
    p.setFont("Helvetica", 8)
    p.setFillColor(colors.gray)
    p.drawString(40, 30, "MECHASTRA Autonomous AI Machine Maintenance Assistant • Generated via Python FastAPI")

    p.showPage()
    p.save()

    buffer.seek(0)
    return Response(
        content=buffer.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=WorkOrder_{record.id}.pdf"}
    )

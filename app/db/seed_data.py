import os
import shutil
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.pdfgen import canvas

from app.core.config import settings
from app.core.security import get_password_hash
from app.db.models import (
    Machine, Component, SparePart, Document,
    TroubleshootingGuide, MaintenanceRecord, User
)
from app.services.document_processor import document_processor
from app.services.knowledge_graph import knowledge_graph
from app.services.qr_service import build_qr_payload, generate_machine_qr_png

DEMO_NOTICE = "DEMONSTRATION DATA - NOT ACTUAL MANUFACTURER-APPROVED DOCUMENTATION"


def _utc_ago(days: int):
    return datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)


def _create_sample_manual_pdf(filename: str, machine_name: str, machine_id: str, model: str, pages_content: list):
    """Generates a multi-page searchable PDF manual labeled clearly as demonstration data."""
    pdf_path = str(settings.DOCUMENTS_DIR / filename)
    c = canvas.Canvas(pdf_path, pagesize=letter)
    w, h = letter

    for page_idx, (section_title, lines) in enumerate(pages_content, start=1):
        # Header banner
        c.setFillColor(colors.HexColor("#0B192C"))
        c.rect(0, h - 75, w, 75, fill=True, stroke=False)
        c.setFillColor(colors.HexColor("#FF6500"))
        c.rect(0, h - 80, w, 5, fill=True, stroke=False)

        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 15)
        c.drawString(40, h - 35, f"MECHASTRA TECHNICAL MANUAL - {machine_name} ({machine_id})")
        c.setFont("Helvetica", 10)
        c.drawString(40, h - 55, f"Model: {model}  |  Page {page_idx} of {len(pages_content)}  |  {section_title}")

        # Demo Watermark Box
        c.setFillColor(colors.HexColor("#FFF3E0"))
        c.rect(40, h - 115, w - 80, 24, fill=True, stroke=True)
        c.setFillColor(colors.HexColor("#E65100"))
        c.setFont("Helvetica-Bold", 9)
        c.drawString(52, h - 106, DEMO_NOTICE)

        # Section Title & Body
        c.setFillColor(colors.HexColor("#0B192C"))
        c.setFont("Helvetica-Bold", 13)
        c.drawString(40, h - 145, section_title)

        y = h - 175
        c.setFillColor(colors.HexColor("#1C2530"))
        c.setFont("Helvetica", 10.5)
        for line in lines:
            c.drawString(45, y, line)
            y -= 18
            if y < 60:
                break

        c.setFillColor(colors.HexColor("#6B7A90"))
        c.setFont("Helvetica", 8.5)
        c.drawString(40, 32, f"Document Ref: {filename} | Asset ID: {machine_id} | Controlled Maintenance Demo Copy")
        c.showPage()

    c.save()
    return pdf_path


def _copy_asset_if_exists(src_path: str, dst_path: str):
    if os.path.exists(src_path) and not os.path.exists(dst_path):
        shutil.copyfile(src_path, dst_path)
    return dst_path if os.path.exists(dst_path) else None


def seed_database(db: Session):
    if db.query(User).first() and db.query(Machine).first():
        _repopulate_knowledge_graph_from_db(db)
        return

    # 1. Seed Demo Accounts (Development-Only Demo Credentials; Hashed in DB; must_change_password=True)
    users = [
        User(
            id="usr_admin_001",
            username="admin@mechastra.demo",
            email="admin@mechastra.demo",
            hashed_password=get_password_hash("MechAdmin@123"),
            full_name="Plant Administrator (Demo)",
            role="admin",
            is_active=True,
            must_change_password=True
        ),
        User(
            id="usr_tech_001",
            username="technician@mechastra.demo",
            email="technician@mechastra.demo",
            hashed_password=get_password_hash("MechUser@123"),
            full_name="Senior Maintenance Technician (Demo)",
            role="technician",
            is_active=True,
            must_change_password=True
        )
    ]
    for u in users:
        if not db.query(User).filter(User.email == u.email).first():
            db.add(u)
    db.flush()

    android_drawables = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "android", "app", "src", "main", "res", "drawable")
    )
    root_qr_dir = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "qr_codes")
    )
    os.makedirs(root_qr_dir, exist_ok=True)

    # =========================================================================
    # SAMPLE MACHINE 1: CNC Milling Machine (CNC001)
    # =========================================================================
    cnc_token = "TKN-CNC001-SECURE"
    cnc_qr = build_qr_payload("CNC001", cnc_token)
    cnc_img = _copy_asset_if_exists(
        os.path.join(android_drawables, "machine_cnc_mill.jpg"),
        str(settings.IMAGES_DIR / "CNC001_machine.jpg")
    )

    m1 = Machine(
        id="CNC001",
        qr_code=cnc_qr,
        qr_token=cnc_token,
        qr_active=True,
        name="CNC Milling Machine",
        category="CNC Milling",
        manufacturer="ABC Industries (Demo)",
        model_number="CNC-X500",
        serial_number="DEMO-CNC001-2026",
        location_bay="Bay 1 - Machining Shop (Demo)",
        installation_date="2024-02-15",
        description=f"[{DEMO_NOTICE}] 5-Axis high-speed CNC machining center equipped with liquid-cooled direct-drive spindle and 480VAC VFD drive.",
        specifications={
            "Spindle Speed": "12,000 RPM",
            "Motor Power": "22.4 kW (30 hp)",
            "X / Y / Z Travel": "1270 x 508 x 635 mm",
            "Power Supply": "480 VAC 3-Phase 60Hz",
            "Coolant Capacity": "208 Liters",
            "Spindle Taper": "CAT 40"
        },
        operating_limits={
            "Max Motor Temp": "65 C",
            "Max Axis Vibration": "1.8 mm/s RMS",
            "Min Chiller Flow": "3.2 L/min",
            "Nominal Air Pressure": "6.2 - 6.9 bar"
        },
        operating_status="OPERATIONAL",
        health_score=94,
        image_path=cnc_img,
        is_active=True,
        is_demo_data=True
    )
    db.add(m1)

    c1_1 = Component(id="CMP-CNC001-SPINDLE", machine_id="CNC001", name="Main Spindle Motor Assembly", part_number="CNC-SP-X500", specifications={"Power": "22.4 kW", "MaxRPM": 12000}, status="GOOD")
    c1_2 = Component(id="CMP-CNC001-COOL", machine_id="CNC001", name="Spindle Chiller & Coolant Pump", part_number="CNC-COOL-300", specifications={"MinFlow": "3.2 L/min", "Pressure": "4.8 bar"}, status="GOOD")
    c1_3 = Component(id="CMP-CNC001-ELEC", machine_id="CNC001", name="VFD Drive & 480V Cabinet TB1", part_number="CNC-VFD-480", specifications={"Breaker": "60A"}, status="GOOD")
    db.add_all([c1_1, c1_2, c1_3])

    sp1_1 = SparePart(id="SP-CNC001-BRG", machine_id="CNC001", component_id=c1_1.id, name="Ceramic Angular Bearing Set 7014C", part_number="DEMO-BRG-7014C", category="MECHANICAL", lead_time_days=2, in_stock_qty=6, unit_cost=340.00)
    sp1_2 = SparePart(id="SP-CNC001-BELT", machine_id="CNC001", component_id=c1_1.id, name="Polyurethane Spindle Drive Belt", part_number="DEMO-BELT-540HTD", category="MECHANICAL", lead_time_days=1, in_stock_qty=10, unit_cost=85.00)
    sp1_3 = SparePart(id="SP-CNC001-FLTR", machine_id="CNC001", component_id=c1_2.id, name="50-Micron Coolant Canister Filter", part_number="DEMO-FLTR-50U", category="CONSUMABLE", lead_time_days=1, in_stock_qty=20, unit_cost=28.50)
    db.add_all([sp1_1, sp1_2, sp1_3])

    cnc_pdf = _create_sample_manual_pdf(
        "demo_cnc001_service_manual.pdf",
        "CNC Milling Machine", "CNC001", "CNC-X500",
        [
            ("Section 1: Overview & Technical Specifications", [
                "Machine Name: CNC Milling Machine (ID: CNC001, Model: CNC-X500, Manufacturer: ABC Industries).",
                "Main Spindle Motor Rated Power: 22.4 kW (30 hp), 12,000 RPM, CAT-40 taper.",
                "Electrical Supply: 480 VAC 3-Phase wired through Main Disconnect Q1 and Terminal Block TB1.",
                "Cooling Requirement: Spindle chiller must supply >= 3.2 L/min at 4.5 to 5.0 bar nominal.",
                "Maximum Allowable Spindle Motor Stator Temperature: 65 C. Shutdown triggers on Error E-504."
            ]),
            ("Section 4.3: Spindle Motor Overheating Diagnostics (Error E-504)", [
                "Problem Meaning: Motor overheating indicates excessive thermal load or blocked cooling in stator jacket.",
                "Possible Cause 1: Chiller coolant flow dropped below 3.2 L/min or clogged 50-micron filter (DEMO-FLTR-50U).",
                "Possible Cause 2: Radiator heat exchanger fins obstructed by aerosolized coolant mist and metal swarf.",
                "Possible Cause 3: Ceramic Spindle Bearing 7014C (Part DEMO-BRG-7014C) preload wear or belt slip.",
                "Initial Safe Inspection: Observe temperature gauge, check chiller sight-glass flow, inspect radiator airflow.",
                "Troubleshooting Step 1 (SAFETY CRITICAL): Lockout/Tagout (LOTO) main 480V disconnect Q1; wait 15 min for VFD capacitor discharge.",
                "Troubleshooting Step 2: Replace 50-micron filter (DEMO-FLTR-50U) and flush chiller lines to restore 4.8 bar flow.",
                "Troubleshooting Step 3: Clean radiator fins with 2-bar regulated dry compressed air.",
                "Troubleshooting Step 4: Verify drive belt (DEMO-BELT-540HTD) deflection (4.0 mm under 15 N force).",
                "Qualified Personnel Warning: Electrical VFD cabinet opening and bearing preload adjustment must only be done by certified personnel."
            ]),
            ("Section 6.2: Cabinet Wiring TB1 & Interlocks", [
                "Terminal Block TB1 feeds Variable Frequency Drive VFD-M1 and Chiller Interlock Relay K12.",
                "24 VDC safety interlock circuit on Terminal 104 connects E-Stop S1 (NC) and flow sensor DI-16.",
                "Check thermistor resistance and 24V relay K12 continuity ONLY after full electrical LOTO isolation."
            ])
        ]
    )
    _, cnc_chunks = document_processor.process_file_into_chunks("DOC-CNC001-MANUAL", "CNC001", cnc_pdf, "CNC-X500 Service Manual (Demo)")
    d1_1 = Document(
        id="DOC-CNC001-MANUAL", machine_id="CNC001", title="CNC-X500 Service & Overheating Manual (Demo)",
        category="SERVICE_MANUAL", version="v2.0", is_current=True, file_path=cnc_pdf,
        file_size_bytes=os.path.getsize(cnc_pdf), mime_type="application/pdf", page_count=3, is_demo_data=True
    )
    db.add(d1_1)
    for chk in cnc_chunks:
        db.add(chk)

    cnc_wiring = _copy_asset_if_exists(
        os.path.join(android_drawables, "manual_wiring_diagram.png"),
        str(settings.DOCUMENTS_DIR / "CNC001_wiring_diagram.png")
    )
    if cnc_wiring:
        d1_2 = Document(
            id="DOC-CNC001-WIRING", machine_id="CNC001", title="CNC001 480V Cabinet & K12 Wiring Diagram (Demo)",
            category="WIRING_DIAGRAM", version="Rev 2.1", is_current=True, file_path=cnc_wiring,
            file_size_bytes=os.path.getsize(cnc_wiring), mime_type="image/png", page_count=1, is_demo_data=True
        )
        db.add(d1_2)
        for chk in document_processor.process_text_into_chunks(
            d1_2.id, "CNC001",
            "Wiring Schematic Rev 2.1: 480V 3-phase L1/L2/L3 Bus through Q1 breaker and Terminal Block TB1 to VFD-M1 Spindle Drive. 24VDC Interlock Relay K12 connects Terminal 104, E-Stop S1, and Chiller Flow Switch DI-16.",
            1, "Wiring Diagram TB1/K12"
        ):
            db.add(chk)

    cnc_cad = _copy_asset_if_exists(
        os.path.join(android_drawables, "manual_cad_drawing.png"),
        str(settings.DOCUMENTS_DIR / "CNC001_cad_drawing.png")
    )
    if cnc_cad:
        d1_3 = Document(
            id="DOC-CNC001-CAD", machine_id="CNC001", title="Spindle Cartridge Cross-Section Drawing 2D (Demo)",
            category="TECHNICAL_DRAWING", version="v3.0", is_current=True, file_path=cnc_cad,
            file_size_bytes=os.path.getsize(cnc_cad), mime_type="image/png", page_count=1, is_demo_data=True
        )
        db.add(d1_3)

    tg1 = TroubleshootingGuide(
        id="TG-CNC001-01", machine_id="CNC001", fault_code="ERR-E504",
        title="Spindle Motor Overheating (> 65 C)",
        symptom="Spindle motor shuts down with alarm E-504 and stator temperature exceeds 65 C.",
        severity="HIGH",
        root_causes=["Restricted chiller coolant flow (< 3.2 L/min)", "Blocked radiator fins", "Worn 7014C ceramic bearing or loose belt"],
        inspection_steps=["Check chiller sight-glass and pressure gauge (Nominal 4.8 bar).", "Apply 480V LOTO at Q1 and wait 15 min for VFD capacitor discharge.", "Replace 50-micron filter (DEMO-FLTR-50U) and clean radiator with 2-bar dry air.", "Inspect Ceramic Bearing 7014C (DEMO-BRG-7014C) and belt tension (DEMO-BELT-540HTD)."],
        safety_precautions=["Apply Lockout/Tagout (LOTO) at 480V main breaker Q1 before opening panels.", "Wait 15 minutes for VFD capacitor discharge below 50V.", "Certified electrician/technician required for 480V/VFD servicing."],
        required_spares=["Ceramic Bearing 7014C (DEMO-BRG-7014C)", "50-Micron Filter (DEMO-FLTR-50U)", "Drive Belt (DEMO-BELT-540HTD)"],
        source_doc_reference="CNC-X500 Service Manual (Demo), Page 2, Sec 4.3"
    )
    mr1 = MaintenanceRecord(
        id="MR-CNC001-01", machine_id="CNC001", fault_title="Quarterly Spindle Chiller Filter & Calibration",
        action_taken="Replaced 50-micron coolant filter and verified spindle thermal sensor curve.",
        replaced_parts=["DEMO-FLTR-50U"], technician_name="Senior Maintenance Technician",
        date_performed=_utc_ago(12), downtime_minutes=60, status="RESOLVED",
        technician_notes="Coolant flow restored to 4.8 bar; spindle peak temp held at 51 C."
    )
    db.add_all([tg1, mr1])

    # Generate QR PNG for CNC001
    generate_machine_qr_png("CNC001", cnc_qr, m1.name, m1.manufacturer, m1.model_number, output_dir=root_qr_dir)
    generate_machine_qr_png("CNC001", cnc_qr, m1.name, m1.manufacturer, m1.model_number)

    # =========================================================================
    # SAMPLE MACHINE 2: Industrial Hydraulic Press (HYD001)
    # =========================================================================
    hyd_token = "TKN-HYD001-SECURE"
    hyd_qr = build_qr_payload("HYD001", hyd_token)
    hyd_img = _copy_asset_if_exists(
        os.path.join(android_drawables, "machine_hyd_press.jpg"),
        str(settings.IMAGES_DIR / "HYD001_machine.jpg")
    )

    m2 = Machine(
        id="HYD001",
        qr_code=hyd_qr,
        qr_token=hyd_token,
        qr_active=True,
        name="Industrial Hydraulic Press",
        category="Hydraulic Press",
        manufacturer="Apex Heavy Machinery (Demo)",
        model_number="HYD-800X",
        serial_number="DEMO-HYD001-2026",
        location_bay="Bay 2 - Heavy Stamping Line (Demo)",
        installation_date="2023-07-10",
        description=f"[{DEMO_NOTICE}] 800-Ton dual-ram industrial hydraulic press with proportional pressure control and safety light curtains.",
        specifications={
            "Pressing Force": "8,000 kN (800 Ton)",
            "Max Circuit Pressure": "315 bar",
            "Motor Power": "75 kW",
            "Oil Reservoir": "1,200 Liters ISO VG 46",
            "Stroke Length": "600 mm"
        },
        operating_limits={
            "Max Hydraulic Temp": "55 C",
            "Safety Relief Threshold": "330 bar",
            "Light Curtain": "Active Interlock"
        },
        operating_status="WARNING",
        health_score=88,
        image_path=hyd_img,
        is_active=True,
        is_demo_data=True
    )
    db.add(m2)

    c2_1 = Component(id="CMP-HYD001-RAM", machine_id="HYD001", name="Main Hydraulic Ram Cylinder", part_number="HYD-CYL-800", specifications={"Bore": "450 mm"}, status="INSPECTION_REQUIRED")
    c2_2 = Component(id="CMP-HYD001-PUMP", machine_id="HYD001", name="75kW Axial Piston Pump & Motor", part_number="HYD-PMP-250", specifications={"MaxBar": 350}, status="GOOD")
    db.add_all([c2_1, c2_2])

    sp2_1 = SparePart(id="SP-HYD001-SEAL", machine_id="HYD001", component_id=c2_1.id, name="High-Pressure Ram Seal Kit", part_number="DEMO-SEAL-800P", category="HYDRAULIC", lead_time_days=4, in_stock_qty=3, unit_cost=850.00)
    sp2_2 = SparePart(id="SP-HYD001-VALVE", machine_id="HYD001", component_id=c2_2.id, name="Proportional Relief Cartridge", part_number="DEMO-VALVE-315", category="HYDRAULIC", lead_time_days=5, in_stock_qty=2, unit_cost=620.00)
    db.add_all([sp2_1, sp2_2])

    hyd_pdf = _create_sample_manual_pdf(
        "demo_hyd001_service_manual.pdf",
        "Industrial Hydraulic Press", "HYD001", "HYD-800X",
        [
            ("Section 1: Overview & Press Limits", [
                "Machine Name: Industrial Hydraulic Press (ID: HYD001, Model: HYD-800X).",
                "Nominal Pressing Force: 800 Ton (8,000 kN) at 315 bar hydraulic circuit pressure.",
                "Hydraulic Oil Type: ISO VG 46 (1,200 Liters), Maximum Temperature: 55 C."
            ]),
            ("Section 5.1: Ram Drift, Pressure Drop & Oil Overheating (ERR-HYD12)", [
                "Possible Cause 1: Worn polyurethane piston seal (DEMO-SEAL-800P) causing internal bypass leak.",
                "Possible Cause 2: Pilot check valve (DEMO-VALVE-315) seat fouled with particulate contamination.",
                "Possible Cause 3: 75kW pump drive motor thermal overload from viscous cold oil or clogged heat exchanger.",
                "SAFETY CRITICAL: Mechanically pin steel safety drop-bars in die space and bleed accumulators to 0 bar.",
                "Troubleshooting Step 1: Isolate electrical supply via LOTO and block the press slide mechanically.",
                "Troubleshooting Step 2: Verify zero hydraulic gauge pressure before loosening manifold fittings.",
                "Troubleshooting Step 3: Inspect check valve seat and install Ram Seal Kit (DEMO-SEAL-800P)."
            ])
        ]
    )
    _, hyd_chunks = document_processor.process_file_into_chunks("DOC-HYD001-MANUAL", "HYD001", hyd_pdf, "HYD-800X Overhaul Manual (Demo)")
    d2_1 = Document(
        id="DOC-HYD001-MANUAL", machine_id="HYD001", title="HYD-800X Hydraulic Overhaul Manual (Demo)",
        category="SERVICE_MANUAL", version="v1.0", is_current=True, file_path=hyd_pdf,
        file_size_bytes=os.path.getsize(hyd_pdf), mime_type="application/pdf", page_count=2, is_demo_data=True
    )
    db.add(d2_1)
    for chk in hyd_chunks:
        db.add(chk)

    tg2 = TroubleshootingGuide(
        id="TG-HYD001-01", machine_id="HYD001", fault_code="ERR-HYD12",
        title="Hydraulic Ram Creep & Pressure Loss",
        symptom="Main press slide creeps > 0.5 mm under dwell load or system pressure drops below 280 bar.",
        severity="CRITICAL",
        root_causes=["Piston seal internal bypass wear (DEMO-SEAL-800P)", "Relief cartridge contamination (DEMO-VALVE-315)"],
        inspection_steps=["Insert steel safety drop-bars mechanically in die gap.", "Bleed accumulator to verified 0 bar gauge pressure.", "Inspect relief cartridge and replace Ram Seal Kit."],
        safety_precautions=["DANGER: Never enter die zone without mechanical safety drop-bars engaged.", "Depressurize accumulators completely to 0 bar before disassembly."],
        required_spares=["Ram Seal Kit (DEMO-SEAL-800P)", "Proportional Relief Cartridge (DEMO-VALVE-315)"],
        source_doc_reference="HYD-800X Manual (Demo), Page 2, Sec 5.1"
    )
    mr2 = MaintenanceRecord(
        id="MR-HYD001-01", machine_id="HYD001", fault_title="Proportional Valve Flush & Oil Sample Check",
        action_taken="Cleaned relief valve spool and filtered 1,200L tank oil to ISO 4406 16/14/11.",
        replaced_parts=["DEMO-VALVE-315"], technician_name="Rajesh Kumar",
        date_performed=_utc_ago(20), downtime_minutes=150, status="MONITORING",
        technician_notes="Dwell pressure stabilized at 305 bar; seal inspection scheduled next PM."
    )
    db.add_all([tg2, mr2])

    generate_machine_qr_png("HYD001", hyd_qr, m2.name, m2.manufacturer, m2.model_number, output_dir=root_qr_dir)
    generate_machine_qr_png("HYD001", hyd_qr, m2.name, m2.manufacturer, m2.model_number)

    # =========================================================================
    # SAMPLE MACHINE 3: Industrial Water Pump (PUMP001)
    # =========================================================================
    pump_token = "TKN-PUMP001-SECURE"
    pump_qr = build_qr_payload("PUMP001", pump_token)
    pump_img_src = os.path.join(android_drawables, "machine_pump.jpg")
    pump_img = _copy_asset_if_exists(pump_img_src, str(settings.IMAGES_DIR / "PUMP001_machine.jpg"))

    m3 = Machine(
        id="PUMP001",
        qr_code=pump_qr,
        qr_token=pump_token,
        qr_active=True,
        name="Industrial Water Pump",
        category="Centrifugal Pump",
        manufacturer="HydroFlow Industrial (Demo)",
        model_number="WP-450 Centrifugal",
        serial_number="DEMO-PUMP001-2026",
        location_bay="Bay 3 - Plant Cooling Station (Demo)",
        installation_date="2024-06-01",
        description=f"[{DEMO_NOTICE}] Heavy-duty 18.5 kW centrifugal utility cooling water pump delivering 450 L/min at 65m head.",
        specifications={
            "Rated Flow": "450 L/min",
            "Rated Head": "65 meters",
            "Drive Motor": "18.5 kW TEFC 415 VAC 3-Phase",
            "Operating Speed": "1,450 RPM",
            "NPSHr": "2.8 meters"
        },
        operating_limits={
            "Max Bearing Temp": "70 C",
            "Max Vibration": "2.2 mm/s RMS",
            "Discharge Pressure": "4.5 - 6.0 bar"
        },
        operating_status="OPERATIONAL",
        health_score=96,
        image_path=pump_img,
        is_active=True,
        is_demo_data=True
    )
    db.add(m3)

    c3_1 = Component(id="CMP-PUMP001-MOTOR", machine_id="PUMP001", name="18.5kW TEFC Electric Drive Motor", part_number="HF-MTR-185", specifications={"Voltage": "415 VAC", "RPM": 1450}, status="GOOD")
    c3_2 = Component(id="CMP-PUMP001-SEAL", machine_id="PUMP001", name="SiC Mechanical Shaft Seal", part_number="HF-SEAL-P450", specifications={"Face": "Silicon Carbide"}, status="GOOD")
    db.add_all([c3_1, c3_2])

    sp3_1 = SparePart(id="SP-PUMP001-SEAL", machine_id="PUMP001", component_id=c3_2.id, name="Mechanical Seal Cartridge SiC", part_number="DEMO-SEAL-P450", category="HYDRAULIC", lead_time_days=2, in_stock_qty=5, unit_cost=210.00)
    sp3_2 = SparePart(id="SP-PUMP001-BRG", machine_id="PUMP001", component_id=c3_1.id, name="Deep Groove Motor Bearing 6309-2Z", part_number="DEMO-BRG-6309", category="MECHANICAL", lead_time_days=1, in_stock_qty=8, unit_cost=65.00)
    db.add_all([sp3_1, sp3_2])

    pump_pdf = _create_sample_manual_pdf(
        "demo_pump001_service_manual.pdf",
        "Industrial Water Pump", "PUMP001", "WP-450 Centrifugal",
        [
            ("Section 1: Centrifugal Pump Specifications", [
                "Machine Name: Industrial Water Pump (ID: PUMP001, Model: WP-450 Centrifugal).",
                "Rated Flow Rate: 450 L/min at 65m head; 18.5 kW TEFC 415 VAC 3-Phase drive motor (1,450 RPM)."
            ]),
            ("Section 3.4: Motor Overheating, Cavitation & Mechanical Seal Diagnostics", [
                "Motor Overheating Causes: Low voltage phase imbalance on 415V motor, blocked cooling fan shroud, or seized 6309-2Z bearing.",
                "Cavitation Causes: Suction strainer clogged, suction valve partially closed, or NPSHa below 2.8m.",
                "Troubleshooting Step 1: Isolate 415VAC starter breaker with Lockout/Tagout (LOTO) and verify 0V.",
                "Troubleshooting Step 2: Clean motor TEFC fan cover and inspect shaft coupling alignment (< 0.05 mm).",
                "Troubleshooting Step 3: Flush suction strainer and replace SiC Mechanical Seal (DEMO-SEAL-P450) or Bearing 6309-2Z if noisy.",
                "Safety Precaution: Close both suction and discharge isolation valves before loosening casing bolts."
            ])
        ]
    )
    _, pump_chunks = document_processor.process_file_into_chunks("DOC-PUMP001-MANUAL", "PUMP001", pump_pdf, "WP-450 Water Pump Manual (Demo)")
    d3_1 = Document(
        id="DOC-PUMP001-MANUAL", machine_id="PUMP001", title="WP-450 Water Pump Service Manual (Demo)",
        category="SERVICE_MANUAL", version="v1.0", is_current=True, file_path=pump_pdf,
        file_size_bytes=os.path.getsize(pump_pdf), mime_type="application/pdf", page_count=2, is_demo_data=True
    )
    db.add(d3_1)
    for chk in pump_chunks:
        db.add(chk)

    tg3 = TroubleshootingGuide(
        id="TG-PUMP001-01", machine_id="PUMP001", fault_code="ERR-PMP04",
        title="Pump Cavitation, Seal Leak & Motor Overload",
        symptom="Gravel-like noise at volute, discharge pressure hunting < 4.5 bar, or motor thermal overload trip.",
        severity="MEDIUM",
        root_causes=["Clogged suction basket strainer", "Worn SiC mechanical seal (DEMO-SEAL-P450)", "Damaged motor bearing 6309-2Z (DEMO-BRG-6309)"],
        inspection_steps=["Verify suction valve is 100% open and check suction vacuum gauge.", "Apply 415V LOTO before removing coupling guard.", "Inspect mechanical seal drip rate and replace bearing 6309-2Z if > 70 C."],
        safety_precautions=["Apply Lockout/Tagout on 415VAC starter panel.", "Close suction and discharge isolation valves before servicing wet end."],
        required_spares=["Mechanical Seal Cartridge SiC (DEMO-SEAL-P450)", "Deep Groove Bearing 6309-2Z (DEMO-BRG-6309)"],
        source_doc_reference="WP-450 Manual (Demo), Page 2, Sec 3.4"
    )
    mr3 = MaintenanceRecord(
        id="MR-PUMP001-01", machine_id="PUMP001", fault_title="Laser Shaft Alignment & Strainer Clean",
        action_taken="Cleaned suction strainer and aligned pump-motor coupling to 0.02 mm offset.",
        replaced_parts=[], technician_name="Arjun Nair",
        date_performed=_utc_ago(7), downtime_minutes=40, status="RESOLVED",
        technician_notes="Bearing temperature steady at 41 C."
    )
    db.add_all([tg3, mr3])

    generate_machine_qr_png("PUMP001", pump_qr, m3.name, m3.manufacturer, m3.model_number, output_dir=root_qr_dir)
    generate_machine_qr_png("PUMP001", pump_qr, m3.name, m3.manufacturer, m3.model_number)

    db.commit()
    _repopulate_knowledge_graph_from_db(db)


def _repopulate_knowledge_graph_from_db(db: Session):
    machines = db.query(Machine).filter(Machine.is_active == True).all()
    for m in machines:
        knowledge_graph.add_node(m.id, m.name, "Machine", {"category": m.category, "manufacturer": m.manufacturer})
        for c in m.components:
            knowledge_graph.add_node(c.id, c.name, "Component", {"part_number": c.part_number, "status": c.status})
            knowledge_graph.add_edge(m.id, c.id, "HAS_COMPONENT")
            for sp in c.spare_parts:
                knowledge_graph.add_node(sp.id, sp.name, "SparePart", {"part_number": sp.part_number, "in_stock": sp.in_stock_qty})
                knowledge_graph.add_edge(c.id, sp.id, "REQUIRES_PART")

        for tg in m.troubleshooting_guides:
            knowledge_graph.add_node(tg.id, tg.title, "Fault", {
                "fault_code": tg.fault_code, "symptom": tg.symptom, "severity": tg.severity
            })
            knowledge_graph.add_edge(m.id, tg.id, "EXHIBITS_FAULT")
            for idx, safety_rule in enumerate(tg.safety_precautions or []):
                safety_id = f"SAFE_{tg.id}_{idx}"
                knowledge_graph.add_node(safety_id, safety_rule, "SafetyRule", {})
                knowledge_graph.add_edge(tg.id, safety_id, "REQUIRES_SAFETY")

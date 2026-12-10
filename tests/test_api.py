import io
import os
import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas
from app.main import app


@pytest.fixture(scope="session")
def client():
    db_file = os.path.join(os.path.dirname(os.path.dirname(__file__)), "mechastra.db")
    if os.path.exists(db_file):
        os.remove(db_file)
    with TestClient(app) as c:
        yield c


def _login(client: TestClient, username: str, password: str) -> str:
    res = client.post(
        "/api/v1/auth/token",
        data={"username": username, "password": password},
    )
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _build_test_pdf_bytes(lines_per_page: list[list[str]]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for page_lines in lines_per_page:
        y = 750
        for line in page_lines:
            c.drawString(50, y, line)
            y -= 20
        c.showPage()
    c.save()
    return buf.getvalue()


def test_health_and_three_sample_machines(client):
    portal = client.get("/")
    assert portal.status_code == 200 and "MECHASTRA" in portal.text

    res = client.get("/api/v1/health")
    assert res.status_code == 200
    assert res.json()["status"] == "HEALTHY"

    machines_res = client.get("/api/v1/machines")
    assert machines_res.status_code == 200
    ids = {m["id"] for m in machines_res.json()}
    assert {"CNC001", "HYD001", "PUMP001"}.issubset(ids)


def test_01_admin_and_technician_login_and_rbac(client):
    admin_res = client.post(
        "/api/v1/auth/token",
        data={"username": "admin@mechastra.demo", "password": "MechAdmin@123"},
    )
    assert admin_res.status_code == 200
    assert admin_res.json()["role"] == "admin"

    tech_res = client.post(
        "/api/v1/auth/token",
        data={"username": "technician@mechastra.demo", "password": "MechUser@123"},
    )
    assert tech_res.status_code == 200
    assert tech_res.json()["role"] == "technician"
    tech_token = tech_res.json()["access_token"]

    # Technician must be denied admin-only machine creation (403)
    denied = client.post(
        "/api/v1/machines",
        json={"name": "Unauthorized Press", "category": "Press", "manufacturer": "X", "model_number": "Y"},
        headers={"Authorization": f"Bearer {tech_token}"},
    )
    assert denied.status_code == 403


def test_02_03_04_admin_create_machine_upload_pdf_and_auto_qr(client):
    admin_token = _login(client, "admin@mechastra.demo", "MechAdmin@123")
    headers = {"Authorization": f"Bearer {admin_token}"}

    # Test 2: Admin adds a new machine (auto-generated QR + custom ID)
    create_res = client.post(
        "/api/v1/machines",
        json={
            "id": "LATHE01",
            "name": "Precision CNC Turret Lathe",
            "category": "Lathe",
            "manufacturer": "DMG Demo Corp",
            "model_number": "CTX-310",
            "location_bay": "Bay 7",
            "specifications": {"Chuck": "210 mm", "Power": "15 kW"},
            "operating_limits": {"Max Bearing Temp": "60 C"}
        },
        headers=headers,
    )
    assert create_res.status_code == 200, create_res.text
    machine = create_res.json()
    assert machine["id"] == "LATHE01"
    assert machine["qr_code"].startswith("mechastra://machine/LATHE01?token=")
    first_qr = machine["qr_code"]

    # Test 4: Verify PNG QR code image generation endpoint returns real PNG
    qr_img_res = client.get("/api/v1/machines/LATHE01/qr-image")
    assert qr_img_res.status_code == 200
    assert qr_img_res.headers["content-type"] == "image/png"
    assert qr_img_res.content[:4] == b"\x89PNG"

    # Test 3: Admin uploads multi-page PDF manual (v1.0) -> real pypdf extraction
    pdf_v1 = _build_test_pdf_bytes([
        ["Section 1: LATHE01 Turret Specifications", "Max chuck RPM is 5000 RPM."],
        ["Section 4.2: Turret Indexing Jam Recovery", "Alarm A-402 occurs when hydraulic turret clamping sensor fails. Isolate 415V power via LOTO first and replace Sensor DEMO-SEN-402."]
    ])
    up_v1 = client.post(
        "/api/v1/documents/upload",
        data={"machine_id": "LATHE01", "title": "CTX-310 Service Manual", "category": "SERVICE_MANUAL", "version": "v1.0"},
        files={"file": ("ctx310_v1.pdf", pdf_v1, "application/pdf")},
        headers=headers,
    )
    assert up_v1.status_code == 200, up_v1.text
    assert up_v1.json()["page_count"] == 2
    assert up_v1.json()["is_current"] is True

    # Test version superseding: upload v2.0 -> marks v1.0 as is_current=False
    pdf_v2 = _build_test_pdf_bytes([
        ["Section 4.2 Updated: Turret Clamping & Hydraulic Reset", "Replace Proximity Switch DEMO-SW-999 after full LOTO electrical isolation."]
    ])
    up_v2 = client.post(
        "/api/v1/documents/upload",
        data={"machine_id": "LATHE01", "title": "CTX-310 Service Manual", "category": "SERVICE_MANUAL", "version": "v2.0"},
        files={"file": ("ctx310_v2.pdf", pdf_v2, "application/pdf")},
        headers=headers,
    )
    assert up_v2.status_code == 200
    assert up_v2.json()["supersedes_document_id"] == up_v1.json()["id"]

    # Ask AI about new uploaded manual -> confirms v2.0 retrieved instead of v1.0
    ai_res = client.post(
        "/api/v1/ai/ask",
        json={"machine_id": "LATHE01", "question": "How to fix turret clamping switch?", "language": "en"}
    )
    assert ai_res.status_code == 200
    ai_data = ai_res.json()
    assert ai_data["is_grounded"] is True
    assert "DEMO-SW-999" in ai_data["answer"] or any("v2.0" in c["document_title"] for c in ai_data["citations"])

    # Test QR Regeneration revokes previous QR token
    regen_res = client.post("/api/v1/machines/LATHE01/qr/regenerate", headers=headers)
    assert regen_res.status_code == 200
    assert regen_res.json()["qr_code"] != first_qr
    revoked_scan = client.get(f"/api/v1/machines/qr/{first_qr}")
    assert revoked_scan.status_code == 403


def test_05_06_dynamic_qr_scanning_distinct_machines(client):
    cnc = client.get("/api/v1/machines/qr/MECHASTRA:MACHINE:CNC001").json()
    hyd = client.get("/api/v1/machines/qr/MECHASTRA:MACHINE:HYD001").json()
    pump = client.get("/api/v1/machines/qr/PUMP001").json()

    assert cnc["id"] == "CNC001" and cnc["name"] == "CNC Milling Machine"
    assert hyd["id"] == "HYD001" and hyd["name"] == "Industrial Hydraulic Press"
    assert pump["id"] == "PUMP001" and pump["name"] == "Industrial Water Pump"


def test_07_08_09_10_11_rag_structured_multimodal_multilingual_chat(client):
    tech_token = _login(client, "technician@mechastra.demo", "MechUser@123")
    headers = {"Authorization": f"Bearer {tech_token}"}

    # Test 7, 8, 9: Structured 7-section grounded answer for CNC001
    resp = client.post(
        "/api/v1/ai/ask",
        json={
            "machine_id": "CNC001",
            "question": "Why is my machine motor overheating?",
            "language": "en"
        },
        headers=headers
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["machine_id"] == "CNC001"
    assert data["is_grounded"] is True
    assert data["problem_understanding"]
    assert len(data["possible_causes"]) > 0
    assert len(data["initial_inspection"]) > 0
    assert len(data["step_by_step_guidance"]) > 0
    assert len(data["safety_warnings"]) > 0
    assert len(data["citations"]) > 0
    assert len(data["suggested_parts"]) > 0
    session_id = data["session_id"]

    # Chat history & clear conversation verification
    hist_res = client.get("/api/v1/ai/sessions/CNC001")
    assert any(s["id"] == session_id for s in hist_res.json())
    msgs_res = client.get(f"/api/v1/ai/sessions/messages/{session_id}")
    assert len(msgs_res.json()) >= 2

    # Test 10: Fault image attachment with question
    img_res = client.post(
        "/api/v1/ai/ask",
        json={
            "machine_id": "CNC001",
            "question": "Attached fault photo of motor spindle overheating",
            "language": "en",
            "session_id": session_id,
            "image_base64": "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP///w=="
        }
    )
    assert img_res.status_code == 200
    assert img_res.json()["is_grounded"] is True

    # Test 11: Tamil multilingual response
    ta_res = client.post(
        "/api/v1/ai/ask",
        json={
            "machine_id": "CNC001",
            "question": "Why is my machine motor overheating?",
            "language": "ta"
        }
    )
    assert ta_res.status_code == 200
    ta_data = ta_res.json()
    assert ta_data["language"] == "ta"
    assert ta_data["is_grounded"] is True
    assert "மோட்டார்" in ta_data["problem_understanding"] or "சரிபார்க்கப்பட்ட" in ta_data["answer"]

    # Clear session
    clr_res = client.delete(f"/api/v1/ai/sessions/{session_id}")
    assert clr_res.status_code == 200


def test_12_invalid_qr_deactivated_machine_and_hallucination_guard(client):
    admin_token = _login(client, "admin@mechastra.demo", "MechAdmin@123")
    headers = {"Authorization": f"Bearer {admin_token}"}

    # Unregistered QR returns 404
    invalid_qr = client.get("/api/v1/machines/qr/NOT-A-VALID-MACHINE-999")
    assert invalid_qr.status_code == 404

    # Deactivate LATHE01 -> QR scan returns 404
    deact = client.post("/api/v1/machines/LATHE01/deactivate", headers=headers)
    assert deact.status_code == 200
    deact_scan = client.get("/api/v1/machines/qr/LATHE01")
    assert deact_scan.status_code == 404

    # Missing document / off-topic question -> hallucination guard blocks (is_grounded=False) + clarifying prompts
    halluc = client.post(
        "/api/v1/ai/ask",
        json={
            "machine_id": "CNC001",
            "question": "How do I bake chocolate cookies using this machine?",
            "language": "en"
        }
    )
    assert halluc.status_code == 200
    assert halluc.json()["is_grounded"] is False
    assert len(halluc.json()["citations"]) == 0
    assert len(halluc.json()["initial_inspection"]) >= 1


def test_13_invalid_credentials_expired_token_and_full_admin_lifecycle(client):
    # Invalid passwords & unknown account return 401
    bad_admin = client.post("/api/v1/auth/token", data={"username": "admin@mechastra.demo", "password": "WrongPassword!"})
    assert bad_admin.status_code == 401
    bad_tech = client.post("/api/v1/auth/token", data={"username": "technician@mechastra.demo", "password": "BadPassword!"})
    assert bad_tech.status_code == 401
    missing_usr = client.post("/api/v1/auth/token", data={"username": "nobody@mechastra.demo", "password": "MechUser@123"})
    assert missing_usr.status_code == 401

    # Invalid / expired Bearer token must fail with 401 on protected endpoint
    me_bad = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"})
    assert me_bad.status_code == 401

    admin_token = _login(client, "admin@mechastra.demo", "MechAdmin@123")
    headers = {"Authorization": f"Bearer {admin_token}"}

    # Full Admin CRUD lifecycle: Create -> Edit -> Add Component/Spare/Fault/Maint/Drawings/Wiring -> Delete
    create_res = client.post(
        "/api/v1/machines",
        json={
            "id": "MILL99",
            "name": "5-Axis Vertical Center",
            "category": "CNC Milling",
            "manufacturer": "DMG Test",
            "model_number": "DMU-50",
            "location_bay": "Bay 9",
            "specifications": {"Power": "18 kW"},
        },
        headers=headers,
    )
    assert create_res.status_code == 200
    qr_code = create_res.json()["qr_code"]

    # Edit machine & merge specs
    upd_res = client.put(
        "/api/v1/machines/MILL99",
        json={"location_bay": "Bay 10", "operating_status": "WARNING", "specifications": {"Power": "18 kW", "RPM": "14000"}},
        headers=headers,
    )
    assert upd_res.status_code == 200
    assert upd_res.json()["location_bay"] == "Bay 10"
    assert upd_res.json()["specifications"]["RPM"] == "14000"

    # Add component, spare part, troubleshooting guide, maintenance record
    cmp_res = client.post("/api/v1/machines/MILL99/components", json={"name": "Servo Axis X", "part_number": "SRV-X1"}, headers=headers)
    assert cmp_res.status_code == 200
    sp_res = client.post("/api/v1/machines/MILL99/spare-parts", json={"name": "Encoder Cable", "part_number": "ENC-99", "in_stock_qty": 4, "unit_cost": 120.0}, headers=headers)
    assert sp_res.status_code == 200
    tg_res = client.post(
        "/api/v1/troubleshooting",
        json={
            "machine_id": "MILL99",
            "fault_code": "ERR-99",
            "title": "X-Axis Servo Alarm",
            "symptom": "Axis following error during rapid move",
            "severity": "HIGH",
            "root_causes": ["Damaged encoder cable ENC-99"],
            "inspection_steps": ["Apply LOTO and check encoder shielding"],
            "safety_precautions": ["Isolate 480V drive power"],
        },
        headers=headers,
    )
    assert tg_res.status_code == 200
    mr_res = client.post(
        "/api/v1/maintenance",
        json={
            "machine_id": "MILL99",
            "fault_title": "X-Axis Encoder Replacement",
            "action_taken": "Replaced shielded encoder harness",
            "replaced_parts": ["ENC-99"],
            "technician_name": "Plant Administrator",
            "downtime_minutes": 45,
        },
    )
    assert mr_res.status_code == 200

    # Upload Technical Drawing & Wiring Diagram PNGs + PDF manual
    tiny_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfeA\x89\x9d\xf5\x00\x00\x00\x00IEND\xaeB`\x82"
    up_draw = client.post(
        "/api/v1/documents/upload",
        data={"machine_id": "MILL99", "title": "MILL99 2D Blueprint", "category": "TECHNICAL_DRAWING", "version": "Rev A"},
        files={"file": ("mill99_cad.png", tiny_png, "image/png")},
        headers=headers,
    )
    assert up_draw.status_code == 200
    up_wire = client.post(
        "/api/v1/documents/upload",
        data={"machine_id": "MILL99", "title": "MILL99 Power Wiring", "category": "WIRING_DIAGRAM", "version": "Rev B"},
        files={"file": ("mill99_wire.png", tiny_png, "image/png")},
        headers=headers,
    )
    assert up_wire.status_code == 200

    # Technician verifies QR (repeated scans) & asks AI across HYD001 & PUMP001 too
    scan1 = client.post("/api/v1/machines/qr/verify", json={"qr_code": qr_code})
    scan2 = client.post("/api/v1/machines/qr/verify", json={"qr_code": qr_code})
    assert scan1.status_code == 200 and scan2.status_code == 200
    assert scan1.json()["id"] == "MILL99"

    for mid, q in [("HYD001", "Why is the hydraulic press ram drifting?"), ("PUMP001", "What causes pump cavitation or motor overheating?")]:
        r = client.post("/api/v1/ai/ask", json={"machine_id": mid, "question": q, "language": "en"})
        assert r.status_code == 200 and r.json()["is_grounded"] is True

    # Admin hard-deletes MILL99 -> verify 404 afterwards
    del_res = client.delete("/api/v1/machines/MILL99", headers=headers)
    assert del_res.status_code == 200
    after_del = client.post("/api/v1/machines/qr/verify", json={"qr_code": qr_code})
    assert after_del.status_code == 404

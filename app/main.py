import logging
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from app.core.config import settings
from app.db.session import engine, Base, SessionLocal, PGVECTOR_ENABLED
from app.db.seed_data import seed_database
from app.api.v1 import (
    auth, machines, documents, ai, troubleshooting, maintenance
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("MECHASTRA")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Creating database tables and seeding initial industrial assets...")
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
        logger.info("MECHASTRA Database & Knowledge Graph online.")
    finally:
        db.close()
    yield


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="MECHASTRA Industrial AI Machine Maintenance Assistant API (RAG, Knowledge Graph, Dynamic QR, RBAC Auth).",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix=settings.API_V1_STR)
app.include_router(machines.router, prefix=settings.API_V1_STR)
app.include_router(documents.router, prefix=settings.API_V1_STR)
app.include_router(ai.router, prefix=settings.API_V1_STR)
app.include_router(troubleshooting.router, prefix=settings.API_V1_STR)
app.include_router(maintenance.router, prefix=settings.API_V1_STR)


@app.get("/", response_class=HTMLResponse)
def web_portal():
    apk_path = Path(settings.STORAGE_DIR).parent.parent / "mechastra-app-debug.apk"
    apk_ready = apk_path.exists()
    apk_mb = f"{apk_path.stat().st_size / (1024 * 1024):.2f} MB" if apk_ready else "Not built"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>MECHASTRA • AI Machine Maintenance Server</title>
<style>
  body {{ font-family: 'Segoe UI', system-ui, sans-serif; margin: 0; background: #0B192C; color: #F4F6F9; }}
  header {{ background: #050D17; border-bottom: 3px solid #FF6500; padding: 18px 28px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }}
  .brand {{ font-size: 22px; font-weight: 800; letter-spacing: 2px; color: #FFFFFF; }}
  .sub {{ font-size: 12px; color: #FF8A00; }}
  .badge {{ background: #1B5E20; color: #C8E6C9; padding: 6px 12px; border-radius: 20px; font-size: 12px; font-weight: 700; }}
  main {{ max-width: 1080px; margin: 28px auto; padding: 0 20px; display: grid; gap: 20px; }}
  .card {{ background: #FFFFFF; color: #1C2530; border-radius: 14px; padding: 20px; box-shadow: 0 8px 24px rgba(0,0,0,0.28); }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 16px; }}
  h2 {{ margin: 0 0 10px; color: #0B192C; font-size: 18px; }}
  .btn {{ display: inline-block; background: #FF6500; color: #fff; text-decoration: none; font-weight: 700; padding: 11px 18px; border-radius: 10px; border: none; cursor: pointer; font-size: 14px; }}
  .btn.navy {{ background: #0B192C; }}
  .qr {{ width: 170px; height: 170px; border: 1px solid #E2E8F0; border-radius: 10px; padding: 6px; background: #fff; }}
  code {{ background: #F1F5F9; padding: 2px 6px; border-radius: 4px; color: #0B192C; }}
  select, input {{ width: 100%; box-sizing: border-box; padding: 10px; margin: 6px 0 10px; border: 1px solid #CBD5E1; border-radius: 8px; font-size: 14px; }}
  pre {{ background: #0F172A; color: #E2E8F0; padding: 14px; border-radius: 10px; white-space: pre-wrap; font-size: 13px; max-height: 360px; overflow: auto; }}
</style>
</head>
<body>
<header>
  <div>
    <div class="brand">MECHASTRA</div>
    <div class="sub">Industrial Machine Maintenance &amp; AI RAG Server</div>
  </div>
  <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
    <span class="badge">ONLINE • v{settings.VERSION}</span>
    <a class="btn navy" href="/docs">Open API Docs (/docs)</a>
    <a class="btn" href="/download/apk">Download Android APK ({apk_mb})</a>
  </div>
</header>
<main>
  <div class="card">
    <h2>1. Install &amp; Connect Mobile App (Android)</h2>
    <p>Download the APK directly to your phone using Wi-Fi or USB, install it, and configure Backend URL inside the app if connecting over LAN.</p>
    <p><strong>Demo Admin:</strong> <code>admin@mechastra.demo</code> / <code>MechAdmin@123</code> &nbsp;|&nbsp; <strong>Demo Technician:</strong> <code>technician@mechastra.demo</code> / <code>MechUser@123</code></p>
    <p><strong>Health API:</strong> <a href="/api/v1/health">/api/v1/health</a> &nbsp;|&nbsp; <strong>APK Ready:</strong> {apk_ready}</p>
  </div>

  <div class="card">
    <h2>2. Scan Machine QR Codes with Phone Camera</h2>
    <div class="grid">
      <div><strong>CNC001 • CNC Milling Machine</strong><br/><img class="qr" src="/api/v1/machines/CNC001/qr-image" alt="CNC001 QR"/></div>
      <div><strong>HYD001 • Hydraulic Press</strong><br/><img class="qr" src="/api/v1/machines/HYD001/qr-image" alt="HYD001 QR"/></div>
      <div><strong>PUMP001 • Water Pump</strong><br/><img class="qr" src="/api/v1/machines/PUMP001/qr-image" alt="PUMP001 QR"/></div>
    </div>
  </div>

  <div class="card">
    <h2>3. Live AI Maintenance Assistant (Browser RAG Test)</h2>
    <div class="grid">
      <div>
        <label>Machine</label>
        <select id="mid">
          <option value="CNC001">CNC001 - CNC Milling Machine</option>
          <option value="HYD001">HYD001 - Industrial Hydraulic Press</option>
          <option value="PUMP001">PUMP001 - Industrial Water Pump</option>
        </select>
      </div>
      <div>
        <label>Language</label>
        <select id="lang">
          <option value="en">English</option>
          <option value="ta">Tamil (தமிழ்)</option>
          <option value="hi">Hindi (हिन्दी)</option>
        </select>
      </div>
    </div>
    <input id="q" value="Why is my machine motor overheating?" placeholder="Ask a machine question..."/>
    <button class="btn" onclick="askAi()">Ask MECHASTRA AI</button>
    <pre id="out">Click 'Ask MECHASTRA AI' to query live FastAPI RAG...</pre>
  </div>
</main>
<script>
async function askAi() {{
  const out = document.getElementById('out');
  out.textContent = 'Querying MECHASTRA RAG backend...';
  try {{
    const r = await fetch('/api/v1/ai/ask', {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify({{
        machine_id: document.getElementById('mid').value,
        question: document.getElementById('q').value,
        language: document.getElementById('lang').value
      }})
    }});
    const j = await r.json();
    out.textContent = JSON.stringify(j, null, 2);
  }} catch (e) {{
    out.textContent = 'Error: ' + e;
  }}
}}
</script>
</body>
</html>"""


@app.get("/download/apk")
def download_apk():
    apk_path = Path(settings.STORAGE_DIR).parent.parent / "mechastra-app-debug.apk"
    if not apk_path.exists():
        raise HTTPException(status_code=404, detail="APK not built yet.")
    return FileResponse(
        path=str(apk_path),
        filename="mechastra-app-debug.apk",
        media_type="application/vnd.android.package-archive"
    )


@app.get("/api/v1/info")
def api_info():
    return {
        "service": "MECHASTRA Industrial AI Assistant API",
        "version": settings.VERSION,
        "docs_url": "/docs",
        "health_check": f"{settings.API_V1_STR}/health"
    }


@app.get(f"{settings.API_V1_STR}/health")
def health_check():
    llm_mode = "openai" if settings.OPENAI_API_KEY else ("gemini" if settings.GEMINI_API_KEY else "db_rag_synthesizer")
    if settings.DATABASE_URL.startswith("postgresql"):
        db_mode = "postgresql+pgvector" if PGVECTOR_ENABLED else "postgresql+json"
    else:
        db_mode = "sqlite"
    return {
        "status": "HEALTHY",
        "system": "MECHASTRA Backend",
        "rag_engine": "ACTIVE",
        "llm_provider": llm_mode,
        "database_backend": db_mode,
        "knowledge_graph": "ONLINE",
        "supported_languages": ["en", "ta", "hi", "de", "es"]
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)

import logging
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker
from app.core.config import settings, BASE_DIR

logger = logging.getLogger("MECHASTRA.DB")
PGVECTOR_ENABLED = False

def _create_resilient_engine():
    global PGVECTOR_ENABLED
    db_url = (settings.DATABASE_URL or "").strip()
    if db_url.startswith("postgres://"):
        db_url = "postgresql+psycopg2://" + db_url[len("postgres://"):]
        settings.DATABASE_URL = db_url

    if db_url.startswith("postgresql"):
        try:
            pg_engine = create_engine(
                db_url,
                connect_args={"connect_timeout": 5},
                pool_pre_ping=True,
            )
            with pg_engine.connect() as conn:
                conn.execute(text("SELECT 1"))

            # Isolate pgvector probe so missing extension/permissions stay on PostgreSQL (JSON fallback)
            try:
                with pg_engine.begin() as conn:
                    already_enabled = conn.execute(
                        text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
                    ).fetchone()
                    if already_enabled:
                        PGVECTOR_ENABLED = True
                    else:
                        available = conn.execute(
                            text("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
                        ).fetchone()
                        if available:
                            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
                            PGVECTOR_ENABLED = True
            except Exception as vec_exc:
                PGVECTOR_ENABLED = False
                logger.warning(
                    "PostgreSQL connected without pgvector (%s). Using JSON embedding column.",
                    vec_exc,
                )

            if not PGVECTOR_ENABLED:
                logger.info("PostgreSQL active with JSON embedding storage (pgvector extension unavailable).")
            return pg_engine
        except Exception as exc:
            fallback_url = f"sqlite:///{BASE_DIR / 'mechastra.db'}"
            logger.warning(
                "PostgreSQL unreachable (%s). Falling back automatically to local SQLite (%s).",
                exc,
                fallback_url,
            )
            settings.DATABASE_URL = fallback_url

    engine_args = {}
    if settings.DATABASE_URL.startswith("sqlite"):
        engine_args["connect_args"] = {"check_same_thread": False}
    return create_engine(settings.DATABASE_URL, **engine_args)

engine = _create_resilient_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


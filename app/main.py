import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from app.core.config import get_settings
from app.core.database import Base, engine, init_postgis_extension


settings = get_settings()
logger = logging.getLogger("ecosystem")
app = FastAPI(title=settings.PROJECT_NAME, version="3.0.0-Sprint3")


cors_origins = (
    ["*"]
    if settings.CORS_ORIGINS.strip() == "*"
    else [origin.strip() for origin in settings.CORS_ORIGINS.split(",") if origin.strip()]
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

MODULES = ["auth", "containers", "routing", "drop_and_go", "governance", "waste_reports", "plant", "feedback"]

def _ensure_sqlite_spatial_tables() -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS containers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code VARCHAR(30) UNIQUE NOT NULL,
                    name VARCHAR(120) NOT NULL,
                    address VARCHAR(200) NOT NULL,
                    latitude FLOAT NOT NULL,
                    longitude FLOAT NOT NULL,
                    geom TEXT NOT NULL,
                    status VARCHAR(30) NOT NULL DEFAULT 'DISPONIBLE',
                    current_reports_count INTEGER NOT NULL DEFAULT 0,
                    capacity_kg FLOAT NOT NULL DEFAULT 150.0,
                    report_threshold INTEGER NULL
                );
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS abandoned_waste_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    citizen_id INTEGER NOT NULL,
                    description VARCHAR(250) NOT NULL,
                    photo_evidence_url TEXT NOT NULL,
                    address_reference VARCHAR(200) NOT NULL,
                    latitude FLOAT NOT NULL,
                    longitude FLOAT NOT NULL,
                    geom TEXT NOT NULL,
                    status VARCHAR(30) NOT NULL DEFAULT 'PENDIENTE',
                    created_at DATETIME NOT NULL
                );
                """
            )
        )


@app.on_event("startup")
def on_startup():
    init_postgis_extension()
    for mod in MODULES:
        try:
            __import__(f"app.modules.{mod}.models")
        except ImportError:
            pass
    if engine.dialect.name == "postgresql":
        Base.metadata.create_all(bind=engine)
        try:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "ALTER TABLE abandoned_waste_reports "
                        "ALTER COLUMN photo_evidence_url TYPE TEXT;"
                    )
                )
        except Exception as exc:
            logger.warning("No se pudo ejecutar migración 001 (photo_evidence_url): %s", exc)
        try:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "ALTER TABLE containers "
                        "ADD COLUMN IF NOT EXISTS report_threshold INTEGER NULL;"
                    )
                )
        except Exception as exc:
            logger.warning("No se pudo ejecutar migración 002 (report_threshold): %s", exc)
        try:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_road_blockages_is_active "
                        "ON road_blockages (is_active);"
                    )
                )
        except Exception as exc:
            logger.warning("No se pudo ejecutar migración 003 (road_blockages index): %s", exc)
    else:
        _ensure_sqlite_spatial_tables()
        spatial_tables = {"containers", "district_boundaries", "abandoned_waste_reports"}
        non_spatial = [
            table for name, table in Base.metadata.tables.items() if name not in spatial_tables
        ]
        Base.metadata.create_all(bind=engine, tables=non_spatial)
    if settings.ENABLE_DEMO_SEED:
        try:
            from app.modules.auth.seed import run_seed as seed_auth
            from app.modules.containers.seed import run_seed as seed_containers
            from app.modules.governance.seed import run_seed as seed_governance

            seed_auth()
            seed_containers()
            seed_governance()
        except Exception as exc:
            logger.error("Error ejecutando seeds de demostración: %s", exc)
    else:
        logger.info("ENABLE_DEMO_SEED=false: omitiendo seeds automáticos.")

for mod in MODULES:
    try:
        module = __import__(f"app.modules.{mod}.router", fromlist=["router"])
        app.include_router(module.router, prefix=settings.API_V1_STR)
    except (ImportError, AttributeError):
        pass


@app.get("/health", tags=["Sistema"])
def health_check():
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def root_redirect():
    return RedirectResponse(url="/app/index.html")


app.mount("/app", StaticFiles(directory="frontend", html=True), name="frontend")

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

@app.on_event("startup")
def on_startup():
    init_postgis_extension()
    for mod in MODULES:
        try:
            __import__(f"app.modules.{mod}.models")
        except ImportError:
            pass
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

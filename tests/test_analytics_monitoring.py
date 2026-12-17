from datetime import datetime
from types import SimpleNamespace
import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import get_db
from app.main import app
from app.modules.auth.models import User, UserRole
from app.modules.auth.security import create_access_token, hash_password
from app.modules.containers.models import ContainerCitizenReport, ContainerFullEvent
from app.modules.drop_and_go.models import DropAndGoRequest
from app.modules.governance.models import MaterialPointMultiplier, SystemParameterPolicy
from app.modules.plant.models import PlantProcessingRecord
from app.modules.rewards.models import (
    RewardItem,
    RewardRedemption,
    WalletTransaction,
)
from app.modules.waste_reports.router import get_waste_report_service
from app.modules.waste_reports.service import WasteReportNotFound
from scripts.seed_demo_data import run_demo_seed


def _auth_header(user_id: int, role: str, email: str) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user_id, role, email)}"}


class _InMemoryWasteResolveService:
    def __init__(self):
        self.items = [SimpleNamespace(id=1, status="PENDIENTE")]

    def resolve_report(self, report_id: int):
        target = next((i for i in self.items if i.id == report_id), None)
        if not target:
            raise WasteReportNotFound("No encontrado")
        target.status = "ATENDIDA"
        return SimpleNamespace(
            id=target.id,
            citizen_id=1,
            description="Residuos en esquina",
            photo_evidence_url="https://placehold.co/600x400",
            address_reference="Av. Alcázar cdra. 4",
            latitude=-12.0278,
            longitude=-77.0312,
            status=target.status,
            created_at=datetime.utcnow(),
        )


def _setup_sqlite_analytics_env():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _register_geo_stubs(dbapi_connection, _connection_record):
        dbapi_connection.create_function("AsBinary", 1, lambda val: val)
        dbapi_connection.create_function("ST_AsEWKB", 1, lambda val: val)
        dbapi_connection.create_function("ST_AsBinary", 1, lambda val: val)

    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE containers (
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
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE abandoned_waste_reports (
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
                )
                """
            )
        )

    for table in (
        User.__table__,
        ContainerCitizenReport.__table__,
        ContainerFullEvent.__table__,
        DropAndGoRequest.__table__,
        SystemParameterPolicy.__table__,
        MaterialPointMultiplier.__table__,
        PlantProcessingRecord.__table__,
        RewardItem.__table__,
        RewardRedemption.__table__,
        WalletTransaction.__table__,
    ):
        table.create(bind=engine)

    with SessionLocal() as db:
        db.add_all(
            [
                User(
                    full_name="María López",
                    email="ciudadano@rimac.pe",
                    password_hash=hash_password("eco2026"),
                    role=UserRole.CIUDADANO,
                    zone_sector="Rímac Centro",
                    eco_points_balance=50,
                ),
                User(
                    full_name="Luis Pérez",
                    email="operario@rimac.pe",
                    password_hash=hash_password("eco2026"),
                    role=UserRole.OPERARIO,
                    zone_sector="Planta Rímac",
                ),
                User(
                    full_name="Juan Admin",
                    email="admin@rimac.pe",
                    password_hash=hash_password("eco2026"),
                    role=UserRole.ADMIN,
                    zone_sector="Municipalidad",
                ),
                SystemParameterPolicy(
                    param_key="DEFAULT_CONTAINER_REPORT_THRESHOLD",
                    param_value=3.0,
                    description="Umbral global",
                ),
                RewardItem(
                    code="REW-TEST-01",
                    name="Bolsa Ecológica",
                    description="Bolsa reutilizable",
                    category="ECOLOGICO",
                    points_cost=40,
                    stock=10,
                    is_active=True,
                ),
            ]
        )
        db.execute(
            text(
                """
                INSERT INTO containers
                    (code, name, address, latitude, longitude, geom, status, current_reports_count, capacity_kg, report_threshold)
                VALUES
                    ('CONT-01', 'Acopio Alameda', 'Alameda 100', -12.0365, -77.0241, 'POINT(-77.0241 -12.0365)', 'LLENO', 3, 150.0, NULL),
                    ('CONT-02', 'Acopio Trujillo', 'Jr. Trujillo 400', -12.0392, -77.0289, 'POINT(-77.0289 -12.0392)', 'LLENO', 4, 150.0, NULL),
                    ('CONT-03', 'Acopio Tarapacá', 'Av. Tarapacá 800', -12.0294, -77.0342, 'POINT(-77.0342 -12.0294)', 'DISPONIBLE', 0, 150.0, NULL)
                """
            )
        )
        db.commit()

    def override_get_db():
        session = SessionLocal()
        try:
            yield session
        finally:
            session.close()

    waste_service = _InMemoryWasteResolveService()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_waste_report_service] = lambda: waste_service
    return TestClient(app), SessionLocal


def test_dashboard_and_monitoring_endpoints_rbac_and_metrics(monkeypatch):
    client, SessionLocal = _setup_sqlite_analytics_env()

    orig_get = httpx.Client.get

    def fake_osrm_timeout(self, url, params=None, **kwargs):
        if "/route/v1/driving/" not in str(url):
            return orig_get(self, url, params=params, **kwargs)
        raise httpx.TimeoutException("offline test fallback")

    monkeypatch.setattr(httpx.Client, "get", fake_osrm_timeout)

    citizen_hdr = _auth_header(1, "CIUDADANO", "ciudadano@rimac.pe")
    driver_hdr = _auth_header(10, "CONDUCTOR", "conductor@rimac.pe")
    admin_hdr = _auth_header(3, "ADMIN", "admin@rimac.pe")
    coord_hdr = _auth_header(4, "COORDINADOR", "coordinador@rimac.pe")
    sup_hdr = _auth_header(5, "SUPERVISOR", "supervisor@rimac.pe")

    try:
        with SessionLocal() as db:
            run_demo_seed(db)

        # Dashboard: 401 without token, 403 for citizen/driver
        assert client.get("/api/v1/governance/dashboard/summary").status_code == 401
        assert client.get("/api/v1/governance/dashboard/summary", headers=citizen_hdr).status_code == 403
        assert client.get("/api/v1/governance/dashboard/summary", headers=driver_hdr).status_code == 403

        # Dashboard: 200 for ADMIN, COORDINADOR, SUPERVISOR
        for hdr in (admin_hdr, coord_hdr, sup_hdr):
            res = client.get("/api/v1/governance/dashboard/summary", headers=hdr)
            assert res.status_code == 200
            body = res.json()
            assert body["total_kg_recycled"] == 22.4
            assert body["kg_by_material"]["PLASTICO"] == 6.4
            assert body["kg_by_material"]["PAPEL"] == 8.0
            assert body["kg_by_material"]["VIDRIO"] == 4.5
            assert body["kg_by_material"]["METAL"] == 3.5
            assert body["total_co2_saved_kg"] == 33.63
            assert body["containers_summary"] == {
                "total": 3,
                "disponibles": 1,
                "llenos": 2,
                "inactivos": 0,
            }
            assert body["packages_summary"]["procesados"] == 4
            assert body["packages_summary"]["recolectados"] == 2
            assert body["rewards_summary"]["active_rewards_count"] == 1
            assert body["pending_waste_reports_count"] == 3

        # Route monitoring: 401 without token, 403 for citizen
        assert client.get("/api/v1/routes/monitoring/summary").status_code == 401
        assert client.get("/api/v1/routes/monitoring/summary", headers=citizen_hdr).status_code == 403

        for hdr in (admin_hdr, coord_hdr, sup_hdr):
            mon = client.get("/api/v1/routes/monitoring/summary?mode=haversine", headers=hdr)
            assert mon.status_code == 200
            mon_body = mon.json()
            assert mon_body["total_stops"] == 2
            assert len(mon_body["ordered_stops"]) == 2
            assert mon_body["total_distance_km"] > 0
            assert mon_body["estimated_total_minutes"] > 0
            assert len(mon_body["route_geometry"]) >= 2
            assert mon_body["containers_status"]["llenos"] == 2
            assert mon_body["containers_status"]["disponibles"] == 1
    finally:
        app.dependency_overrides.clear()


def test_rbac_separation_between_admin_coordinator_and_supervisor():
    client, _ = _setup_sqlite_analytics_env()
    admin_hdr = _auth_header(3, "ADMIN", "admin@rimac.pe")
    coord_hdr = _auth_header(4, "COORDINADOR", "coordinador@rimac.pe")
    sup_hdr = _auth_header(5, "SUPERVISOR", "supervisor@rimac.pe")

    staff_payload = {
        "full_name": "Nuevo Conductor",
        "email": "nuevo.conductor@rimac.pe",
        "password": "secret123",
        "role": "CONDUCTOR",
        "zone_sector": "Rímac Centro",
    }

    try:
        # COORDINADOR & SUPERVISOR blocked from staff management & global policies
        for hdr in (coord_hdr, sup_hdr):
            assert client.get("/api/v1/governance/policies", headers=hdr).status_code == 200
            assert client.post("/api/v1/governance/staff", headers=hdr, json=staff_payload).status_code == 403
            assert client.get("/api/v1/governance/staff", headers=hdr).status_code == 403
            assert client.delete("/api/v1/governance/staff/2", headers=hdr).status_code == 403
            assert (
                client.put(
                    "/api/v1/governance/policies/parameters/DEFAULT_CONTAINER_REPORT_THRESHOLD",
                    headers=hdr,
                    json={"param_value": 4, "description": "Intento"},
                ).status_code
                == 403
            )
            assert (
                client.post(
                    "/api/v1/governance/policies/multipliers",
                    headers=hdr,
                    json={"material_type": "PLASTICO", "points_per_kg": 10, "co2_saved_per_kg": 1.5},
                ).status_code
                == 403
            )

        # ADMIN can manage staff and policies
        assert client.post("/api/v1/governance/staff", headers=admin_hdr, json=staff_payload).status_code == 201

        # ADMIN & COORDINADOR can calibrate container thresholds and resolve waste reports
        assert (
            client.patch("/api/v1/containers/3/threshold", headers=coord_hdr, json={"report_threshold": 2}).status_code
            == 200
        )
        assert (
            client.patch("/api/v1/containers/3/threshold", headers=admin_hdr, json={"report_threshold": 3}).status_code
            == 200
        )
        assert client.patch("/api/v1/waste-reports/1/resolve", headers=coord_hdr).status_code == 200

        # SUPERVISOR is read-only on container calibration and waste report resolution
        assert (
            client.patch("/api/v1/containers/3/threshold", headers=sup_hdr, json={"report_threshold": 2}).status_code
            == 403
        )
        assert client.patch("/api/v1/waste-reports/1/resolve", headers=sup_hdr).status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_demo_seed_is_idempotent():
    _, SessionLocal = _setup_sqlite_analytics_env()
    try:
        with SessionLocal() as db:
            first = run_demo_seed(db)
            assert first["waste_reports_created"] == 3
            assert first["processed_packages_created"] == 4
            assert first["queue_packages_created"] == 2
            assert first["wallet_transactions_created"] == 1

            second = run_demo_seed(db)
            assert second == {
                "waste_reports_created": 0,
                "processed_packages_created": 0,
                "queue_packages_created": 0,
                "wallet_transactions_created": 0,
            }

            assert db.scalar(select(func.count(PlantProcessingRecord.id))) == 4
            assert db.scalar(select(func.count(DropAndGoRequest.id))) == 6
            assert db.scalar(select(func.count(WalletTransaction.id))) == 1
            assert db.scalar(text("SELECT COUNT(*) FROM abandoned_waste_reports")) == 3
    finally:
        app.dependency_overrides.clear()

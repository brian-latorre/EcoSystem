from datetime import datetime
from types import SimpleNamespace
import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import get_db
from app.main import app
from app.modules.auth.models import User, UserRole
from app.modules.auth.security import create_access_token, hash_password
from app.modules.containers.models import ContainerCitizenReport, ContainerFullEvent
from app.modules.drop_and_go.models import CitizenAlertNotification, DropAndGoRequest
from app.modules.governance.models import MaterialPointMultiplier, SystemParameterPolicy
from app.modules.plant.models import PlantProcessingRecord
from app.modules.routing.models import RoadBlockage
from app.modules.waste_reports.router import get_waste_report_service
from app.modules.waste_reports.service import (
    InvalidWasteReportLocation,
    WasteReportAlreadyResolved,
    WasteReportNotFound,
)


def _auth_header(user_id: int, role: str, email: str) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user_id, role, email)}"}


class _InMemoryWasteService:
    def __init__(self):
        self.items = []

    def create_waste_report(self, payload):
        if not (-12.05 <= payload.latitude <= -12.00 and -77.06 <= payload.longitude <= -77.00):
            raise InvalidWasteReportLocation("La ubicación debe estar dentro del Rímac")
        item = SimpleNamespace(
            id=len(self.items) + 1,
            citizen_id=payload.citizen_id,
            description=payload.description,
            photo_evidence_url=payload.photo_evidence_url,
            address_reference=payload.address_reference,
            latitude=payload.latitude,
            longitude=payload.longitude,
            status="PENDIENTE",
            created_at=datetime.utcnow(),
        )
        self.items.append(item)
        return item

    def list_reports(self, status_filter=None):
        if status_filter is None:
            return list(self.items)
        return [i for i in self.items if i.status == status_filter]

    def resolve_report(self, report_id: int):
        target = next((i for i in self.items if i.id == report_id), None)
        if target is None:
            raise WasteReportNotFound("La denuncia no existe")
        if target.status == "ATENDIDA":
            raise WasteReportAlreadyResolved("La denuncia ya fue atendida")
        target.status = "ATENDIDA"
        return target


def _setup_full_sqlite_env():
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

    for table in (
        User.__table__,
        ContainerCitizenReport.__table__,
        ContainerFullEvent.__table__,
        DropAndGoRequest.__table__,
        CitizenAlertNotification.__table__,
        SystemParameterPolicy.__table__,
        MaterialPointMultiplier.__table__,
        PlantProcessingRecord.__table__,
        RoadBlockage.__table__,
    ):
        table.create(bind=engine)

    with SessionLocal() as db:
        db.add_all(
            [
                User(
                    full_name="Admin Municipal",
                    email="admin@rimac.gob.pe",
                    password_hash=hash_password("eco2026"),
                    role=UserRole.ADMIN,
                    zone_sector="Rímac Centro",
                ),
                User(
                    full_name="Conductor Turno",
                    email="conductor@rimac.gob.pe",
                    password_hash=hash_password("eco2026"),
                    role=UserRole.CONDUCTOR,
                    zone_sector="Rímac Centro",
                ),
                User(
                    full_name="Operario Planta",
                    email="operario@rimac.gob.pe",
                    password_hash=hash_password("eco2026"),
                    role=UserRole.OPERARIO,
                    zone_sector="Planta Rímac",
                ),
                SystemParameterPolicy(
                    param_key="DEFAULT_CONTAINER_REPORT_THRESHOLD",
                    param_value=3.0,
                    description="Umbral global",
                ),
                MaterialPointMultiplier(
                    material_type="PLASTICO",
                    points_per_kg=6,
                    co2_saved_per_kg=1.5,
                ),
            ]
        )
        db.execute(
            text(
                """
                INSERT INTO containers
                    (code, name, address, latitude, longitude, geom, status, current_reports_count, capacity_kg, report_threshold)
                VALUES
                    ('CONT-REG-01', 'Acopio Alcázar', 'Av. Alcázar 300', -12.0271, -77.0315, 'POINT(-77.0315 -12.0271)', 'DISPONIBLE', 0, 150.0, 2),
                    ('CONT-REG-02', 'Acopio Alameda', 'Alameda 100', -12.0365, -77.0241, 'POINT(-77.0241 -12.0365)', 'LLENO', 3, 150.0, NULL)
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

    waste_service = _InMemoryWasteService()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_waste_report_service] = lambda: waste_service
    return TestClient(app), SessionLocal


def test_rbac_guards_enforce_401_and_403_across_sprint3_modules():
    client, _ = _setup_full_sqlite_env()
    citizen_hdr = _auth_header(10, "CIUDADANO", "vecino10@rimac.pe")
    driver_hdr = _auth_header(2, "CONDUCTOR", "conductor@rimac.gob.pe")
    try:
        # Routing endpoints require operational roles
        assert client.get("/api/v1/routes/optimal-daily?mode=haversine").status_code == 401
        assert client.get("/api/v1/routes/optimal-daily?mode=haversine", headers=citizen_hdr).status_code == 403
        assert client.get("/api/v1/routes/blockages").status_code == 401
        assert client.post(
            "/api/v1/routes/blockages",
            headers=citizen_hdr,
            json={"label": "Cierre", "latitude": -12.03, "longitude": -77.03, "radius_m": 80},
        ).status_code == 403
        assert client.delete("/api/v1/routes/blockages/1", headers=citizen_hdr).status_code == 403

        # Plant operational reads require plant/admin roles
        assert client.get("/api/v1/plant/packages/pending").status_code == 401
        assert client.get("/api/v1/plant/packages/pending", headers=citizen_hdr).status_code == 403
        assert client.get("/api/v1/plant/history", headers=driver_hdr).status_code == 403

        # Drop & Go citizen endpoints enforce auth & ownership
        assert client.post(
            "/api/v1/drop-and-go/requests",
            json={
                "citizen_id": 10,
                "container_code": "CONT-REG-01",
                "material_type": "PLASTICO",
                "weight_range_declared": "0-5kg",
                "zone_sector": "Av. Alcázar",
            },
        ).status_code == 401
        assert client.post(
            "/api/v1/drop-and-go/requests",
            headers=citizen_hdr,
            json={
                "citizen_id": 999,
                "container_code": "CONT-REG-01",
                "material_type": "PLASTICO",
                "weight_range_declared": "0-5kg",
                "zone_sector": "Av. Alcázar",
            },
        ).status_code == 403
        assert client.get("/api/v1/drop-and-go/requests/citizen/999", headers=citizen_hdr).status_code == 403
        assert client.get("/api/v1/drop-and-go/notifications/999", headers=citizen_hdr).status_code == 403

        # Waste reports require auth & ownership on create
        assert client.get("/api/v1/waste-reports/pending").status_code == 401
        assert client.post(
            "/api/v1/waste-reports/",
            headers=citizen_hdr,
            json={
                "citizen_id": 999,
                "description": "Intento suplantación",
                "photo_evidence_url": "data:image/jpeg;base64,abc",
                "address_reference": "Av. Alcázar",
                "latitude": -12.0271,
                "longitude": -77.0315,
            },
        ).status_code == 403

        # Governance policies read requires auth
        assert client.get("/api/v1/governance/policies").status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_validation_guards_reject_invalid_payloads_with_422():
    client, _ = _setup_full_sqlite_env()
    admin_hdr = _auth_header(1, "ADMIN", "admin@rimac.gob.pe")
    citizen_hdr = _auth_header(10, "CIUDADANO", "vecino10@rimac.pe")
    try:
        # Unsafe photo evidence scheme rejected
        bad_photo = client.post(
            "/api/v1/waste-reports/",
            headers=citizen_hdr,
            json={
                "citizen_id": 10,
                "description": "Basura en esquina",
                "photo_evidence_url": "javascript:alert(1)",
                "address_reference": "Jr. Trujillo",
                "latitude": -12.0271,
                "longitude": -77.0315,
            },
        )
        assert bad_photo.status_code == 422

        # Non-positive governance parameter and multiplier rejected
        bad_param = client.put(
            "/api/v1/governance/policies/parameters/DEFAULT_CONTAINER_REPORT_THRESHOLD",
            headers=admin_hdr,
            json={"param_value": 0, "description": "Invalido"},
        )
        assert bad_param.status_code == 422

        bad_mult = client.post(
            "/api/v1/governance/policies/multipliers",
            headers=admin_hdr,
            json={"material_type": "PLASTICO", "points_per_kg": -3, "co2_saved_per_kg": 1.0},
        )
        assert bad_mult.status_code == 422

        # Short staff password rejected
        bad_staff = client.post(
            "/api/v1/governance/staff",
            headers=admin_hdr,
            json={
                "full_name": "Test User",
                "email": "short@rimac.gob.pe",
                "password": "123",
                "role": "CONDUCTOR",
            },
        )
        assert bad_staff.status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_end_to_end_sprint3_integrated_flow(monkeypatch):
    client, _ = _setup_full_sqlite_env()

    orig_get = httpx.Client.get

    def fake_osrm_timeout(self, url, params=None, **kwargs):
        if "/route/v1/driving/" not in str(url):
            return orig_get(self, url, params=params, **kwargs)
        raise httpx.TimeoutException("offline test fallback")

    monkeypatch.setattr(httpx.Client, "get", fake_osrm_timeout)

    try:
        # 1. Citizen registration and login returning JWT + zone_sector
        reg_1 = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Lucia Quispe",
                "email": "lucia@rimac.pe",
                "password": "password123",
                "zone_sector": "Av. Alcázar",
            },
        )
        assert reg_1.status_code == 201
        reg_2 = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Marco Diaz",
                "email": "marco@rimac.pe",
                "password": "password123",
                "zone_sector": "Av. Alcázar",
            },
        )
        assert reg_2.status_code == 201

        login_1 = client.post(
            "/api/v1/auth/login",
            json={
                "email": "lucia@rimac.pe",
                "password": "password123",
                "expected_role": "CIUDADANO",
            },
        )
        assert login_1.status_code == 200
        citizen_1 = login_1.json()
        assert citizen_1["zone_sector"] == "Av. Alcázar"
        c1_hdr = {"Authorization": f"Bearer {citizen_1['access_token']}"}

        login_2 = client.post(
            "/api/v1/auth/login",
            json={
                "email": "marco@rimac.pe",
                "password": "password123",
                "expected_role": "CIUDADANO",
            },
        )
        c2_hdr = {"Authorization": f"Bearer {login_2.json()['access_token']}"}
        driver_hdr = _auth_header(2, "CONDUCTOR", "conductor@rimac.gob.pe")
        operator_hdr = _auth_header(3, "OPERARIO", "operario@rimac.gob.pe")
        admin_hdr = _auth_header(1, "ADMIN", "admin@rimac.gob.pe")

        # 2. Container threshold reached with 2 distinct citizens (individual override = 2)
        r1 = client.post(
            "/api/v1/containers/1/report-full",
            headers=c1_hdr,
            json={"citizen_id": citizen_1["user_id"]},
        )
        assert r1.status_code == 200
        assert r1.json()["current_status"] == "DISPONIBLE"

        r2 = client.post(
            "/api/v1/containers/1/report-full",
            headers=c2_hdr,
            json={"citizen_id": login_2.json()["user_id"]},
        )
        assert r2.status_code == 200
        assert r2.json()["current_status"] == "LLENO"

        # 3. Drop & Go bag creation using citizen's sector
        bag_res = client.post(
            "/api/v1/drop-and-go/requests",
            headers=c1_hdr,
            json={
                "citizen_id": citizen_1["user_id"],
                "container_code": "CONT-REG-01",
                "material_type": "PLASTICO",
                "weight_range_declared": "0-5kg",
                "zone_sector": citizen_1["zone_sector"],
            },
        )
        assert bag_res.status_code == 201
        package_code = bag_res.json()["package_code"]

        # 4. TSP routing modes (haversine, road, two_opt) work cleanly even if OSRM times out
        for mode in ("haversine", "road", "two_opt"):
            route_res = client.get(f"/api/v1/routes/optimal-daily?mode={mode}", headers=driver_hdr)
            assert route_res.status_code == 200
            plan = route_res.json()
            assert plan["total_stops"] == 2
            assert len(plan["route_geometry"]) >= 2

        # 5. Driver announces arrival in citizen sector -> notification created
        ann = client.post(
            "/api/v1/drop-and-go/sectors/Av.%20Alc%C3%A1zar/announce-arrival",
            headers=driver_hdr,
        )
        assert ann.status_code == 200
        notifs = client.get(
            f"/api/v1/drop-and-go/notifications/{citizen_1['user_id']}",
            headers=c1_hdr,
        )
        assert notifs.status_code == 200
        assert len(notifs.json()) == 1
        assert package_code in notifs.json()[0]["message"]

        # 6. Driver marks container emptied -> bag transitions to RECOLECTADA
        emp = client.post(
            "/api/v1/drop-and-go/containers/CONT-REG-01/empty",
            headers=driver_hdr,
        )
        assert emp.status_code == 200

        # 7. Plant operator weighs bag -> points credited to citizen
        pending_plant = client.get("/api/v1/plant/packages/pending", headers=operator_hdr)
        assert pending_plant.status_code == 200
        assert any(p["package_code"] == package_code for p in pending_plant.json())

        proc = client.post(
            f"/api/v1/plant/packages/{package_code}/process",
            headers=operator_hdr,
            json={
                "verified_weight_kg": 3.0,
                "verified_material": "PLASTICO",
                "is_contaminated": False,
                "operator_id": 999,
                "observations": "Botellas PET limpias",
            },
        )
        assert proc.status_code == 200
        proc_body = proc.json()
        assert proc_body["points_awarded"] == 18
        assert proc_body["citizen_new_balance"] == 18

        # 8. Citizen files waste report & admin resolves it
        wr = client.post(
            "/api/v1/waste-reports/",
            headers=c1_hdr,
            json={
                "citizen_id": citizen_1["user_id"],
                "description": "Residuos acumulados en esquina",
                "photo_evidence_url": "data:image/jpeg;base64,abc123",
                "address_reference": "Av. Alcázar cdra. 3",
                "latitude": -12.0271,
                "longitude": -77.0315,
            },
        )
        assert wr.status_code == 201
        report_id = wr.json()["id"]

        resolved = client.patch(f"/api/v1/waste-reports/{report_id}/resolve", headers=admin_hdr)
        assert resolved.status_code == 200
        assert resolved.json()["status"] == "ATENDIDA"
    finally:
        app.dependency_overrides.clear()

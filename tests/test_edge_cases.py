import logging
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core import database
from app.core.database import get_db
from app.main import app
from app.modules.auth.models import User, UserRole
from app.modules.auth.security import create_access_token, hash_password
from app.modules.containers.models import ContainerCitizenReport, ContainerFullEvent
from app.modules.containers.schemas import ContainerCreate
from app.modules.drop_and_go.models import CitizenAlertNotification, DropAndGoRequest
from app.modules.governance.models import MaterialPointMultiplier, SystemParameterPolicy
from app.modules.plant.models import PlantProcessingRecord
from app.modules.rewards.models import WalletTransaction
from app.modules.routing.repository import RoutingContainerRepository


def _auth_header(user_id: int, role: str, email: str) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user_id, role, email)}"}


def _setup_sqlite_app():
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
        WalletTransaction.__table__,
    ):
        table.create(bind=engine)

    with SessionLocal() as db:
        db.add_all(
            [
                User(
                    full_name="Admin Municipal",
                    email="admin@rimac.pe",
                    password_hash=hash_password("eco2026"),
                    role=UserRole.ADMIN,
                    zone_sector="Municipalidad",
                ),
                User(
                    full_name="María López",
                    email="ciudadano@rimac.pe",
                    password_hash=hash_password("eco2026"),
                    role=UserRole.CIUDADANO,
                    zone_sector="Alameda de los Descalzos",
                ),
                User(
                    full_name="Carlos Rojas",
                    email="conductor@rimac.pe",
                    password_hash=hash_password("eco2026"),
                    role=UserRole.CONDUCTOR,
                    zone_sector="Rímac Centro",
                ),
                SystemParameterPolicy(
                    param_key="DEFAULT_CONTAINER_REPORT_THRESHOLD",
                    param_value=2.0,
                    description="Umbral test",
                ),
            ]
        )
        db.execute(
            text(
                """
                INSERT INTO containers
                    (code, name, address, latitude, longitude, geom, status, current_reports_count, capacity_kg, report_threshold)
                VALUES
                    ('CONT-EDGE-01', 'Acopio Edge', 'Av. Tarapacá 100', -12.0294, -77.0342, 'POINT(-77.0342 -12.0294)', 'DISPONIBLE', 0, 150.0, 1)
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

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), SessionLocal


def test_regression_init_postgis_skips_non_postgres(monkeypatch):
    sqlite_engine = create_engine("sqlite:///:memory:")
    monkeypatch.setattr(database, "engine", sqlite_engine)
    # Must not execute Postgres-only "CREATE EXTENSION IF NOT EXISTS postgis;"
    database.init_postgis_extension()


def test_regression_auth_validates_short_password_and_normalizes_email():
    client, _ = _setup_sqlite_app()
    try:
        short_pwd = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Vecino Nuevo",
                "email": "nuevo@rimac.pe",
                "password": "123",
                "zone_sector": "Rímac Centro",
            },
        )
        assert short_pwd.status_code == 422

        blank_name = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "   ",
                "email": "blank@rimac.pe",
                "password": "password123",
                "zone_sector": "Rímac Centro",
            },
        )
        assert blank_name.status_code == 422

        created = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Vecino Caso",
                "email": "Vecino.Caso@Rimac.pe",
                "password": "password123",
                "zone_sector": "Caquetá",
            },
        )
        assert created.status_code == 201

        dup = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Otro Nombre",
                "email": "vecino.caso@rimac.pe",
                "password": "password123",
                "zone_sector": "Caquetá",
            },
        )
        assert dup.status_code == 409

        login_ok = client.post(
            "/api/v1/auth/login",
            json={
                "email": "VECINO.CASO@rimac.pe",
                "password": "password123",
                "expected_role": "CIUDADANO",
            },
        )
        assert login_ok.status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_regression_governance_cannot_deactivate_admin_or_citizen():
    client, _ = _setup_sqlite_app()
    admin_hdr = _auth_header(1, "ADMIN", "admin@rimac.pe")
    try:
        # User 1 is ADMIN, User 2 is CIUDADANO, User 3 is CONDUCTOR
        assert client.delete("/api/v1/governance/staff/1", headers=admin_hdr).status_code == 404
        assert client.delete("/api/v1/governance/staff/2", headers=admin_hdr).status_code == 404

        # Staff member (CONDUCTOR id=3) can be deactivated once, second attempt returns 404
        assert client.delete("/api/v1/governance/staff/3", headers=admin_hdr).status_code == 200
        assert client.delete("/api/v1/governance/staff/3", headers=admin_hdr).status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_regression_container_create_schema_rejects_empty_and_negative():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        ContainerCreate(
            code="",
            name="Acopio",
            address="Av. Alcázar",
            latitude=-12.03,
            longitude=-77.03,
            capacity_kg=100,
        )

    with pytest.raises(ValidationError):
        ContainerCreate(
            code="CONT-NEG-01",
            name="Acopio",
            address="Av. Alcázar",
            latitude=-12.03,
            longitude=-77.03,
            capacity_kg=-10,
        )


def test_regression_routing_repo_logs_warning_on_db_error(caplog):
    engine = create_engine("sqlite:///:memory:")
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    with SessionLocal() as db:
        repo = RoutingContainerRepository(db)
        with caplog.at_level(logging.WARNING, logger="ecosystem.routing"):
            # containers table does not exist in this bare memory DB
            result = repo.get_full_stops_or_fallback([])
        assert result == []
        assert any("contenedores llenos" in rec.message for rec in caplog.records)


def test_edge_cases_across_containers_routing_drop_and_go_plant_and_governance():
    client, _ = _setup_sqlite_app()
    citizen_hdr = _auth_header(2, "CIUDADANO", "ciudadano@rimac.pe")
    driver_hdr = _auth_header(3, "CONDUCTOR", "conductor@rimac.pe")
    operator_hdr = _auth_header(4, "OPERARIO", "operario@rimac.pe")
    admin_hdr = _auth_header(1, "ADMIN", "admin@rimac.pe")
    try:
        # 1. Malformed Bearer token rejected with 401
        assert (
            client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"}).status_code
            == 401
        )

        # 2. Container threshold=1 turns LLENO on first vote, rejects same citizen with 409,
        #    but allows another citizen to keep reporting on a full container
        r1 = client.post(
            "/api/v1/containers/1/report-full",
            headers=citizen_hdr,
            json={"citizen_id": 2},
        )
        assert r1.status_code == 200
        assert r1.json()["current_status"] == "LLENO"

        dup_full = client.post(
            "/api/v1/containers/1/report-full",
            headers=citizen_hdr,
            json={"citizen_id": 2},
        )
        assert dup_full.status_code == 409

        other_citizen_hdr = _auth_header(99, "CIUDADANO", "vecino99@rimac.pe")
        r2 = client.post(
            "/api/v1/containers/1/report-full",
            headers=other_citizen_hdr,
            json={"citizen_id": 99},
        )
        assert r2.status_code == 200
        assert r2.json()["reports_registered"] == 2
        assert r2.json()["current_status"] == "LLENO"

        # 3. Drop & Go create + accent-insensitive arrival notification + empty reset
        bag = client.post(
            "/api/v1/drop-and-go/requests",
            headers=citizen_hdr,
            json={
                "citizen_id": 2,
                "container_code": "CONT-EDGE-01",
                "material_type": "PAPEL",
                "weight_range_declared": "0-5kg",
                "zone_sector": "Alameda de los Descalzos",
            },
        )
        assert bag.status_code == 201
        pkg_code = bag.json()["package_code"]

        arr = client.post(
            "/api/v1/drop-and-go/sectors/alameda%20de%20los%20descalzos/announce-arrival",
            headers=driver_hdr,
        )
        assert arr.status_code == 200
        notifs = client.get("/api/v1/drop-and-go/notifications/2", headers=citizen_hdr).json()
        assert len(notifs) == 1

        # 4. Plant rejects uncollected package (400) before driver empties container
        early_proc = client.post(
            f"/api/v1/plant/packages/{pkg_code}/process",
            headers=operator_hdr,
            json={
                "verified_weight_kg": 2.0,
                "verified_material": "PAPEL",
                "is_contaminated": False,
            },
        )
        assert early_proc.status_code == 400

        emptied = client.post(
            "/api/v1/drop-and-go/containers/CONT-EDGE-01/empty",
            headers=driver_hdr,
        )
        assert emptied.status_code == 200

        # 5. Plant rejects 0 kg when not contaminated (422) and double processing (409)
        zero_wt = client.post(
            f"/api/v1/plant/packages/{pkg_code}/process",
            headers=operator_hdr,
            json={
                "verified_weight_kg": 0.0,
                "verified_material": "PAPEL",
                "is_contaminated": False,
            },
        )
        assert zero_wt.status_code == 422

        ok_proc = client.post(
            f"/api/v1/plant/packages/{pkg_code}/process",
            headers=operator_hdr,
            json={
                "verified_weight_kg": 2.0,
                "verified_material": "PAPEL",
                "is_contaminated": False,
            },
        )
        assert ok_proc.status_code == 200
        assert ok_proc.json()["points_awarded"] == 6

        dup_proc = client.post(
            f"/api/v1/plant/packages/{pkg_code}/process",
            headers=operator_hdr,
            json={
                "verified_weight_kg": 2.0,
                "verified_material": "PAPEL",
                "is_contaminated": False,
            },
        )
        assert dup_proc.status_code == 409

        # 6. Governance rejects invalid staff role with 422
        bad_role = client.post(
            "/api/v1/governance/staff",
            headers=admin_hdr,
            json={
                "full_name": "Invalid Role",
                "email": "badrole@rimac.pe",
                "password": "password123",
                "role": "ADMIN",
            },
        )
        assert bad_role.status_code == 422

        # 7. Public access portals and shell assets serve 200 without internal jargon or dashed borders
        for asset in (
            "/app/index.html",
            "/app/acceso-personal.html",
            "/app/assets/eco-shell.js",
            "/app/assets/eco-shell.css",
        ):
            page_res = client.get(asset)
            assert page_res.status_code == 200
            assert "UAT" not in page_res.text
            assert "border-dashed" not in page_res.text
    finally:
        app.dependency_overrides.clear()


def test_drop_and_go_batch_multiple_materials():
    client, _ = _setup_sqlite_app()
    citizen_hdr = _auth_header(2, "CIUDADANO", "ciudadano@rimac.pe")
    driver_hdr = _auth_header(3, "CONDUCTOR", "conductor@rimac.pe")
    try:
        # 1. Batch with multiple materials generates unique tracking codes
        res = client.post(
            "/api/v1/drop-and-go/requests/batch",
            headers=citizen_hdr,
            json={
                "citizen_id": 2,
                "container_code": "CONT-EDGE-01",
                "zone_sector": "Rímac Centro",
                "bags": [
                    {"material_type": "PLASTICO", "weight_range_declared": "0-5kg"},
                    {"material_type": "VIDRIO", "weight_range_declared": "5-10kg"},
                    {"material_type": "PAPEL", "weight_range_declared": "0-5kg"},
                ],
            },
        )
        assert res.status_code == 201, res.text
        created = res.json()
        assert len(created) == 3
        codes = {item["package_code"] for item in created}
        assert len(codes) == 3
        assert [item["material_type"] for item in created] == ["PLASTICO", "VIDRIO", "PAPEL"]

        # 2. Same citizen can keep registering additional bags at the same container
        extra = client.post(
            "/api/v1/drop-and-go/requests/batch",
            headers=citizen_hdr,
            json={
                "citizen_id": 2,
                "container_code": "CONT-EDGE-01",
                "zone_sector": "Rímac Centro",
                "bags": [
                    {"material_type": "METAL", "weight_range_declared": "0-5kg"},
                ],
            },
        )
        assert extra.status_code == 201
        assert len(extra.json()) == 1

        # 3. Empty bag list rejected with 422, mismatched citizen_id rejected with 403
        empty_res = client.post(
            "/api/v1/drop-and-go/requests/batch",
            headers=citizen_hdr,
            json={
                "citizen_id": 2,
                "container_code": "CONT-EDGE-01",
                "zone_sector": "Rímac Centro",
                "bags": [],
            },
        )
        assert empty_res.status_code == 422

        forged_res = client.post(
            "/api/v1/drop-and-go/requests/batch",
            headers=citizen_hdr,
            json={
                "citizen_id": 999,
                "container_code": "CONT-EDGE-01",
                "zone_sector": "Rímac Centro",
                "bags": [{"material_type": "PLASTICO", "weight_range_declared": "0-5kg"}],
            },
        )
        assert forged_res.status_code == 403

        # 4. All 4 bags are listed and collected together when container is emptied
        listed = client.get("/api/v1/drop-and-go/requests/citizen/2", headers=citizen_hdr)
        assert listed.status_code == 200
        assert len(listed.json()) == 4

        empty_cont = client.post(
            "/api/v1/drop-and-go/containers/CONT-EDGE-01/empty",
            headers=driver_hdr,
        )
        assert empty_cont.status_code == 200

        after_empty = client.get("/api/v1/drop-and-go/requests/citizen/2", headers=citizen_hdr)
        assert after_empty.status_code == 200
        assert all(item["status"] == "RECOLECTADA" for item in after_empty.json())
    finally:
        app.dependency_overrides.clear()

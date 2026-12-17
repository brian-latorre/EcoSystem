import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import get_db
from app.main import app
from app.modules.auth.security import create_access_token
from app.modules.containers.models import (
    Container,
    ContainerCitizenReport,
    ContainerFullEvent,
)
from app.modules.containers.service import ContainerThresholdService
from app.modules.governance.models import SystemParameterPolicy


def _setup_sqlite_threshold_env():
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

    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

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
    ContainerCitizenReport.__table__.create(bind=engine)
    ContainerFullEvent.__table__.create(bind=engine)
    SystemParameterPolicy.__table__.create(bind=engine)

    db = TestingSession()
    db.add(
        SystemParameterPolicy(
            param_key="DEFAULT_CONTAINER_REPORT_THRESHOLD",
            param_value=5.0,
            description="Umbral global de prueba",
        )
    )
    db.execute(
        text(
            """
            INSERT INTO containers
                (code, name, address, latitude, longitude, geom, status, current_reports_count, capacity_kg, report_threshold)
            VALUES
                ('CONT-OVR-01', 'Acopio Override', 'Av. Alcázar 100', -12.031, -77.029, 'POINT(-77.029 -12.031)', 'DISPONIBLE', 0, 150.0, 2),
                ('CONT-INH-02', 'Acopio Heredado', 'Jr. Trujillo 200', -12.032, -77.030, 'POINT(-77.030 -12.032)', 'DISPONIBLE', 0, 150.0, NULL)
            """
        )
    )
    db.commit()
    db.close()

    def override_get_db():
        session = TestingSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), TestingSession


def test_container_own_threshold_overrides_global_policy():
    client, SessionLocal = _setup_sqlite_threshold_env()
    try:
        with SessionLocal() as db:
            service = ContainerThresholdService(db)
            first = service.report_container_full(container_id=1, citizen_id=101)
            assert first["threshold_required"] == 2
            assert first["current_status"] == "DISPONIBLE"

            second = service.report_container_full(container_id=1, citizen_id=102)
            assert second["threshold_required"] == 2
            assert second["current_status"] == "LLENO"
            assert second["ready_for_tsp_collection"] is True
    finally:
        app.dependency_overrides.clear()


def test_null_report_threshold_inherits_global_policy():
    client, SessionLocal = _setup_sqlite_threshold_env()
    try:
        with SessionLocal() as db:
            service = ContainerThresholdService(db)
            first = service.report_container_full(container_id=2, citizen_id=201)
            assert first["threshold_required"] == 5
            assert first["current_status"] == "DISPONIBLE"
    finally:
        app.dependency_overrides.clear()


def test_patch_threshold_rbac_validation_and_auto_full_transition():
    client, SessionLocal = _setup_sqlite_threshold_env()
    try:
        # Sin token -> 401
        no_auth = client.patch("/api/v1/containers/2/threshold", json={"report_threshold": 2})
        assert no_auth.status_code == 401

        # CIUDADANO -> 403
        citizen_token = create_access_token(50, "CIUDADANO", "vecino@rimac.pe")
        forbidden = client.patch(
            "/api/v1/containers/2/threshold",
            headers={"Authorization": f"Bearer {citizen_token}"},
            json={"report_threshold": 2},
        )
        assert forbidden.status_code == 403

        admin_token = create_access_token(1, "ADMIN", "admin@rimac.gob.pe")
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        # Umbral < 1 -> 422
        invalid_low = client.patch(
            "/api/v1/containers/2/threshold",
            headers=admin_headers,
            json={"report_threshold": 0},
        )
        assert invalid_low.status_code == 422

        # Registrar 2 reportes en contenedor 2 (umbral global 5 -> sigue DISPONIBLE)
        with SessionLocal() as db:
            service = ContainerThresholdService(db)
            service.report_container_full(container_id=2, citizen_id=301)
            service.report_container_full(container_id=2, citizen_id=302)

        # Reducir umbral individual a 2 -> debe pasar automáticamente a LLENO
        updated = client.patch(
            "/api/v1/containers/2/threshold",
            headers=admin_headers,
            json={"report_threshold": 2},
        )
        assert updated.status_code == 200
        body = updated.json()
        assert body["report_threshold"] == 2
        assert body["status"] == "LLENO"

        # Restaurar a null en contenedor 1 para heredar global
        reset_null = client.patch(
            "/api/v1/containers/1/threshold",
            headers=admin_headers,
            json={"report_threshold": None},
        )
        assert reset_null.status_code == 200
        assert reset_null.json()["report_threshold"] is None
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def calibration():
    try:
        yield _setup_sqlite_threshold_env()
    finally:
        app.dependency_overrides.clear()


def _headers(role):
    token = create_access_token(7, role, "test@example.org")
    return {"Authorization": f"Bearer {token}"}


PATCH_URL = "/api/v1/containers/1/threshold"
POLICY_URL = "/api/v1/governance/policies/parameters/DEFAULT_CONTAINER_REPORT_THRESHOLD"


@pytest.mark.parametrize("value", [51, 1.5, True, "2"])
def test_invalid_threshold_preserves_override(calibration, value):
    client, sessions = calibration
    for body in ({}, {"report_threshold": value}):
        assert client.patch(PATCH_URL, headers=_headers("ADMIN"), json=body).status_code == 422
    with sessions() as db:
        assert db.get(Container, 1).report_threshold == 2


@pytest.mark.parametrize("role", ["SUPERVISOR", "CONDUCTOR", "OPERARIO"])
def test_non_calibrating_roles_cannot_reset(calibration, role):
    client, _ = calibration
    response = client.patch(PATCH_URL, headers=_headers(role), json={"report_threshold": None})
    assert response.status_code == 403


def test_coordinator_limits_and_global_precedence(calibration):
    client, sessions = calibration
    headers = _headers("COORDINADOR")
    policy = {"param_value": 1, "description": "Prueba"}
    assert client.put(POLICY_URL, headers=headers, json=policy).status_code == 403
    assert client.put(POLICY_URL, headers=_headers("ADMIN"), json=policy).status_code == 200
    assert client.patch(PATCH_URL, headers=headers, json={"report_threshold": 50}).status_code == 200
    with sessions() as db:
        vote = ContainerThresholdService(db).report_container_full(1, 101)
        assert vote["threshold_required"] == 50
        assert vote["current_status"] == "DISPONIBLE"
    for value in (None, 1, 50):
        result = client.patch(PATCH_URL, headers=headers, json={"report_threshold": value})
        assert result.status_code == 200
        assert result.json()["status"] == "LLENO"
        assert result.json()["report_threshold"] == value
    with sessions() as db:
        assert db.query(ContainerFullEvent).count() == 1


def test_missing_or_inactive_container(calibration):
    client, sessions = calibration
    with sessions.begin() as db:
        db.get(Container, 1).status = "INACTIVO"
    for url in (PATCH_URL, "/api/v1/containers/999/threshold"):
        result = client.patch(url, headers=_headers("ADMIN"), json={"report_threshold": 1})
        assert result.status_code == 404


@pytest.mark.parametrize("value", [0.5, 2.5, 51])
def test_global_threshold_range(calibration, value):
    client, _ = calibration
    result = client.put(POLICY_URL, headers=_headers("ADMIN"),
                        json={"param_value": value, "description": "Prueba"})
    assert result.status_code == 422

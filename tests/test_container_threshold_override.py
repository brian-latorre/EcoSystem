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

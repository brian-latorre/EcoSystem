from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.core.database import Base, get_db
from app.main import app
from app.modules.auth.security import create_access_token
from app.modules.governance.repository import User


def _admin_headers():
    token = create_access_token(1, "ADMIN", "admin@rimac.gob.pe")
    return {"Authorization": f"Bearer {token}"}


def _build_test_client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    User.__table__.create(bind=engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def test_register_and_list_operational_staff():
    client = _build_test_client()
    headers = _admin_headers()
    try:
        res_driver = client.post(
            "/api/v1/governance/staff",
            headers=headers,
            json={
                "full_name": "Carlos Rojas",
                "email": "carlos.conductor@rimac.gob.pe",
                "password": "secret123",
                "role": "CONDUCTOR",
                "zone_sector": "Rímac Centro",
            },
        )
        assert res_driver.status_code == 201
        body = res_driver.json()
        assert body["role"] == "CONDUCTOR"
        assert "password_hash" not in body

        res_operator = client.post(
            "/api/v1/governance/staff",
            headers=headers,
            json={
                "full_name": "Luis Perez",
                "email": "luis.operario@rimac.gob.pe",
                "password": "secret123",
                "role": "OPERARIO",
                "zone_sector": "Planta Rímac",
            },
        )
        assert res_operator.status_code == 201

        res_list = client.get("/api/v1/governance/staff", headers=headers)
        assert res_list.status_code == 200
        roles = {item["role"] for item in res_list.json()}
        assert {"CONDUCTOR", "OPERARIO"}.issubset(roles)

        assert client.get("/api/v1/governance/staff").status_code == 401
        citizen_token = create_access_token(99, "CIUDADANO", "vecino@rimac.pe")
        assert client.get(
            "/api/v1/governance/staff",
            headers={"Authorization": f"Bearer {citizen_token}"},
        ).status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_duplicate_staff_email_returns_conflict_and_deactivate_works():
    client = _build_test_client()
    headers = _admin_headers()
    try:
        payload = {
            "full_name": "Ana Torres",
            "email": "ana.coord@rimac.gob.pe",
            "password": "secret123",
            "role": "COORDINADOR",
            "zone_sector": "Alameda",
        }
        created = client.post("/api/v1/governance/staff", headers=headers, json=payload)
        assert created.status_code == 201
        staff_id = created.json()["id"]

        duplicate = client.post("/api/v1/governance/staff", headers=headers, json=payload)
        assert duplicate.status_code == 409

        deactivated = client.delete(f"/api/v1/governance/staff/{staff_id}", headers=headers)
        assert deactivated.status_code == 200

        staff_list = client.get("/api/v1/governance/staff", headers=headers).json()
        target = next(s for s in staff_list if s["id"] == staff_id)
        assert target["is_active"] is False
    finally:
        app.dependency_overrides.clear()


def test_activate_staff_and_rbac():
    client = _build_test_client()
    headers = _admin_headers()
    try:
        created = client.post(
            "/api/v1/governance/staff",
            headers=headers,
            json={
                "full_name": "Pedro Quispe",
                "email": "pedro.sup@rimac.gob.pe",
                "password": "secret123",
                "role": "SUPERVISOR",
                "zone_sector": "Rímac Norte",
            },
        )
        assert created.status_code == 201
        staff_id = created.json()["id"]

        deactivated = client.delete(f"/api/v1/governance/staff/{staff_id}", headers=headers)
        assert deactivated.status_code == 200

        # Sin token -> 401; rol no ADMIN -> 403
        assert client.patch(f"/api/v1/governance/staff/{staff_id}/activate").status_code == 401
        coord_token = create_access_token(50, "COORDINADOR", "coord@rimac.pe")
        assert (
            client.patch(
                f"/api/v1/governance/staff/{staff_id}/activate",
                headers={"Authorization": f"Bearer {coord_token}"},
            ).status_code
            == 403
        )

        # Reactivación por ADMIN -> 200 y estado activo
        reactivated = client.patch(
            f"/api/v1/governance/staff/{staff_id}/activate",
            headers=headers,
        )
        assert reactivated.status_code == 200

        staff_list = client.get("/api/v1/governance/staff", headers=headers).json()
        target = next(s for s in staff_list if s["id"] == staff_id)
        assert target["is_active"] is True

        # Usuario inexistente -> 404
        missing = client.patch("/api/v1/governance/staff/99999/activate", headers=headers)
        assert missing.status_code == 404
    finally:
        app.dependency_overrides.clear()

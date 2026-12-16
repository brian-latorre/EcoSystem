from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import get_db
from app.main import app
from app.modules.auth.security import create_access_token
from app.modules.feedback.models import UserFeedbackReport


def _setup_feedback_client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    UserFeedbackReport.__table__.create(bind=engine)

    def override_get_db():
        session = TestingSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def _auth_header(user_id: int, role: str, email: str) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user_id, role, email)}"}


def test_submit_feedback_public_201_and_list_newest_first():
    client = _setup_feedback_client()
    try:
        r1 = client.post(
            "/api/v1/feedback",
            json={
                "evaluator_name": "  Ana Torres  ",
                "evaluator_team": "  Grupo 2  ",
                "role_tested": "CIUDADANO",
                "category": "APRECIACION",
                "rating": 5,
                "module_affected": "ciudadano",
                "description": "El mapa carga rápido y el código Drop & Go se genera bien.",
            },
        )
        assert r1.status_code == 201
        b1 = r1.json()
        assert b1["evaluator_name"] == "Ana Torres"
        assert b1["evaluator_team"] == "Grupo 2"
        assert b1["status"] == "ABIERTA"

        r2 = client.post(
            "/api/v1/feedback",
            json={
                "evaluator_name": "Luis Vega",
                "role_tested": "CONDUCTOR",
                "category": "BUG",
                "rating": 3,
                "module_affected": "conductor",
                "description": "Al recargar bloqueos conviene mostrar mensaje cuando no hay.",
            },
        )
        assert r2.status_code == 201

        listed = client.get("/api/v1/feedback")
        assert listed.status_code == 200
        items = listed.json()
        assert len(items) == 2
        assert items[0]["id"] == r2.json()["id"]
        assert items[1]["id"] == b1["id"]
    finally:
        app.dependency_overrides.clear()


def test_feedback_validation_rejects_invalid_payloads_with_422():
    client = _setup_feedback_client()
    try:
        base = {
            "evaluator_name": "Evaluador UAT",
            "role_tested": "GENERAL",
            "category": "MEJORA_UX",
            "rating": 4,
            "module_affected": "index",
            "description": "Texto suficientemente largo para probar validaciones.",
        }

        for bad_rating in (0, 6):
            res = client.post("/api/v1/feedback", json={**base, "rating": bad_rating})
            assert res.status_code == 422

        assert (
            client.post("/api/v1/feedback", json={**base, "category": "OTRO"}).status_code
            == 422
        )
        assert (
            client.post("/api/v1/feedback", json={**base, "role_tested": "INVITADO"}).status_code
            == 422
        )
        assert (
            client.post("/api/v1/feedback", json={**base, "description": "   "}).status_code
            == 422
        )
        assert (
            client.post("/api/v1/feedback", json={**base, "description": "abc"}).status_code
            == 422
        )
        assert (
            client.post("/api/v1/feedback", json={**base, "evaluator_name": " a "}).status_code
            == 422
        )
        assert (
            client.post("/api/v1/feedback", json={**base, "description": "  abc  "}).status_code
            == 422
        )

        blank_team = client.post("/api/v1/feedback", json={**base, "evaluator_team": "   "})
        assert blank_team.status_code == 201
        assert blank_team.json()["evaluator_team"] is None
    finally:
        app.dependency_overrides.clear()


def test_feedback_summary_and_protected_resolve_lifecycle():
    client = _setup_feedback_client()
    try:
        empty_summary = client.get("/api/v1/feedback/summary")
        assert empty_summary.status_code == 200
        assert empty_summary.json() == {
            "total_reports": 0,
            "average_rating": 0.0,
            "by_category": {"APRECIACION": 0, "BUG": 0, "MEJORA_UX": 0},
            "open_count": 0,
            "resolved_count": 0,
        }

        c1 = client.post(
            "/api/v1/feedback",
            json={
                "evaluator_name": "Evaluador 1",
                "role_tested": "CIUDADANO",
                "category": "APRECIACION",
                "rating": 5,
                "module_affected": "ciudadano",
                "description": "Buen flujo general en el mapa.",
            },
        ).json()
        c2 = client.post(
            "/api/v1/feedback",
            json={
                "evaluator_name": "Evaluador 2",
                "role_tested": "ADMIN",
                "category": "BUG",
                "rating": 3,
                "module_affected": "admin",
                "description": "Botón de actualizar requiere confirmación visual.",
            },
        ).json()

        # Unauthenticated and non-admin roles rejected
        assert client.patch(f"/api/v1/feedback/{c2['id']}/resolve").status_code == 401
        citizen_hdr = _auth_header(10, "CIUDADANO", "vecino@rimac.pe")
        driver_hdr = _auth_header(11, "CONDUCTOR", "driver@rimac.pe")
        assert (
            client.patch(f"/api/v1/feedback/{c2['id']}/resolve", headers=citizen_hdr).status_code
            == 403
        )
        assert (
            client.patch(f"/api/v1/feedback/{c2['id']}/resolve", headers=driver_hdr).status_code
            == 403
        )

        # Admin, Coordinador, Supervisor can resolve
        admin_hdr = _auth_header(1, "ADMIN", "admin@rimac.pe")
        coord_hdr = _auth_header(2, "COORDINADOR", "coord@rimac.pe")
        res_ok = client.patch(f"/api/v1/feedback/{c2['id']}/resolve", headers=admin_hdr)
        assert res_ok.status_code == 200
        assert res_ok.json()["status"] == "RESUELTA"

        # Second resolve returns 409 Conflict
        res_dup = client.patch(f"/api/v1/feedback/{c2['id']}/resolve", headers=coord_hdr)
        assert res_dup.status_code == 409

        # Missing report returns 404 Not Found
        assert client.patch("/api/v1/feedback/9999/resolve", headers=admin_hdr).status_code == 404

        summary = client.get("/api/v1/feedback/summary")
        assert summary.status_code == 200
        assert summary.json() == {
            "total_reports": 2,
            "average_rating": 4.0,
            "by_category": {"APRECIACION": 1, "BUG": 1, "MEJORA_UX": 0},
            "open_count": 1,
            "resolved_count": 1,
        }
        assert c1["status"] == "ABIERTA"
    finally:
        app.dependency_overrides.clear()

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.core.database import get_db
from app.main import app
from app.modules.auth.models import User, UserRole
from app.modules.auth.security import create_access_token, decode_access_token, hash_password


def _setup_auth_client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    User.__table__.create(bind=engine)

    db = TestingSession()
    db.add(
        User(
            full_name="Carlos Rojas",
            email="conductor@rimac.pe",
            password_hash=hash_password("eco2026"),
            role=UserRole.CONDUCTOR,
            zone_sector="Rimac Centro",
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
    return TestClient(app)


def test_jwt_create_and_decode_roundtrip():
    token = create_access_token(7, "CIUDADANO", "vecino@rimac.pe")
    claims = decode_access_token(token)
    assert claims["sub"] == "7"
    assert claims["role"] == "CIUDADANO"
    assert claims["email"] == "vecino@rimac.pe"

    with pytest.raises(ValueError):
        decode_access_token(token + "tampered")


def test_login_returns_valid_jwt_and_enforces_role():
    client = _setup_auth_client()
    try:
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Maria Lopez",
                "email": "maria@rimac.pe",
                "password": "secret",
                "zone_sector": "Rimac Centro",
            },
        )
        assert reg.status_code == 201

        ok_login = client.post(
            "/api/v1/auth/login",
            json={
                "email": "conductor@rimac.pe",
                "password": "eco2026",
                "expected_role": "CONDUCTOR",
            },
        )
        assert ok_login.status_code == 200
        body = ok_login.json()
        assert body["token_type"] == "bearer"
        claims = decode_access_token(body["access_token"])
        assert claims["role"] == "CONDUCTOR"

        wrong_role = client.post(
            "/api/v1/auth/login",
            json={
                "email": "conductor@rimac.pe",
                "password": "eco2026",
                "expected_role": "ADMIN",
            },
        )
        assert wrong_role.status_code == 403

        me_ok = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {body['access_token']}"},
        )
        assert me_ok.status_code == 200
        assert me_ok.json()["role"] == "CONDUCTOR"

        assert client.get("/api/v1/auth/me").status_code == 401
        assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer invalid"}).status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_seed_creates_coordinator_and_supervisor_idempotently(monkeypatch):
    from sqlalchemy import select
    from app.modules.auth import seed as auth_seed

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    User.__table__.create(bind=engine)
    monkeypatch.setattr(auth_seed, "SessionLocal", TestingSession)

    auth_seed.run_seed()
    auth_seed.run_seed()

    with TestingSession() as db:
        coord = db.scalar(select(User).where(User.email == "coordinador@rimac.pe"))
        sup = db.scalar(select(User).where(User.email == "supervisor@rimac.pe"))
        assert coord is not None
        assert coord.role == UserRole.COORDINADOR
        assert coord.zone_sector == "Rímac Centro"
        assert sup is not None
        assert sup.role == UserRole.SUPERVISOR
        assert sup.zone_sector == "Rímac Centro"


def test_openapi_exposes_http_bearer_security_scheme():
    client = TestClient(app)
    res = client.get("/openapi.json")
    assert res.status_code == 200
    spec = res.json()

    schemes = spec.get("components", {}).get("securitySchemes", {})
    assert "HTTPBearer" in schemes
    assert schemes["HTTPBearer"]["type"] == "http"
    assert schemes["HTTPBearer"]["scheme"] == "bearer"

    me_security = spec["paths"]["/api/v1/auth/me"]["get"].get("security", [])
    assert {"HTTPBearer": []} in me_security

    validate_security = spec["paths"]["/api/v1/rewards/redemptions/{coupon_code}/validate"][
        "post"
    ].get("security", [])
    assert {"HTTPBearer": []} in validate_security

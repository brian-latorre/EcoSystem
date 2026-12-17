import base64
import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.main import app
from app.modules.auth.models import User, UserRole
from app.modules.auth.repository import UserRepository
from app.modules.auth.security import (
    hash_password, verify_password, is_legacy_password_hash,
)
from app.modules.auth.schemas import LoginInput
from app.modules.auth.service import AuthService, InvalidCredentialsError
from app.modules.drop_and_go.models import DropAndGoRequest
from app.modules.drop_and_go.observers import ContainerUnavailableError
from app.modules.drop_and_go.service import DropAndGoService
from app.modules.drop_and_go.schemas import DropAndGoCreateInput
from pydantic import ValidationError


def test_password_hash_salted_and_legacy_migration():
    first = hash_password("demo-password")
    second = hash_password("demo-password")
    assert first != second
    assert verify_password("demo-password", first)
    assert not verify_password("wrong-password", first)
    legacy = hashlib.sha256(b"demo-password").hexdigest()
    engine = create_engine("sqlite:///:memory:")
    try:
        User.__table__.create(engine)
        with Session(engine) as db:
            db.add(User(full_name="Test User", email="test@rimac.pe",
                        password_hash=legacy, role=UserRole.CIUDADANO))
            db.commit()
            service = AuthService(UserRepository(db))
            with pytest.raises(InvalidCredentialsError):
                service.login(LoginInput(email="test@rimac.pe", password="wrong",
                                         expected_role=UserRole.CIUDADANO))
            assert db.scalar(select(User)).password_hash == legacy
            service.login(LoginInput(email="test@rimac.pe", password="demo-password",
                                     expected_role=UserRole.CIUDADANO))
            stored = db.scalar(select(User)).password_hash
            assert not is_legacy_password_hash(stored)
            assert verify_password("demo-password", stored)
    finally:
        engine.dispose()


def _sign(header, payload):
    def encode(data):
        return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()
    body = f"{encode(header)}.{encode(payload)}"
    signature = hmac.new(get_settings().JWT_SECRET_KEY.encode(), body.encode(), hashlib.sha256).digest()
    return f"{body}.{base64.urlsafe_b64encode(signature).rstrip(b'=').decode()}"


@pytest.mark.parametrize("case", ["expired", "invalid_role", "list_payload", "wrong_alg",
                                  "invalid_sub", "noncanonical"])
def test_malformed_or_expired_jwt_returns_401(case, monkeypatch):
    # Freeze time so expiration at exactly now is deterministic.
    now = 1700000000
    monkeypatch.setattr("app.modules.auth.security.time.time", lambda: now)
    header = {"alg": "HS256", "typ": "JWT"}
    claims = {"sub": "1", "role": "CIUDADANO", "email": "test@rimac.pe",
              "iat": now - 1, "exp": now + 60}
    if case == "expired":
        claims["exp"] = now
    elif case == "invalid_role":
        claims["role"] = "UNKNOWN"
    elif case == "list_payload":
        claims = []
    elif case == "wrong_alg":
        header["alg"] = "none"
    elif case == "invalid_sub":
        claims["sub"] = "0"
    token = _sign(header, claims)
    if case == "noncanonical":
        token += "!"
    client = TestClient(app)
    try:
        assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    finally:
        client.close()


@pytest.mark.parametrize("field,value", [
    ("container_code", "x" * 31), ("material_type", "x" * 41),
    ("weight_range_declared", "x" * 31), ("zone_sector", "x" * 81),
    ("container_code", "  "),
])
def test_drop_and_go_rejects_invalid_fields(field, value):
    payload = dict(citizen_id=1, container_code="C1", material_type="PAPEL",
                   weight_range_declared="0-5kg", zone_sector="Rimac")
    payload[field] = value
    with pytest.raises(ValidationError):
        DropAndGoCreateInput(**payload)


@pytest.mark.parametrize("scenario", ["active", "inactive", "missing", "db_error"])
def test_empty_container_is_atomic(scenario):
    engine = create_engine("sqlite:///:memory:")
    try:
        DropAndGoRequest.__table__.create(engine)
        with Session(engine) as db:
            db.execute(text("CREATE TABLE containers (id INTEGER PRIMARY KEY, code TEXT, "
                            "status TEXT, current_reports_count INTEGER)"))
            if scenario != "db_error":
                db.execute(text("CREATE TABLE container_citizen_reports (container_id INTEGER)"))
                db.execute(text("INSERT INTO container_citizen_reports VALUES (1)"))
            if scenario != "missing":
                db.execute(text("INSERT INTO containers VALUES (1, 'C1', :s, 3)"),
                           {"s": "INACTIVO" if scenario == "inactive" else "LLENO"})
            package = DropAndGoRequest(citizen_id=1, container_code="C1",
                                       material_type="PAPEL", weight_range_declared="0-5kg",
                                       zone_sector="Rimac")
            db.add(package)
            db.commit()
            service = DropAndGoService(db)
            if scenario == "active":
                service.mark_container_emptied("C1")
                assert package.status == "RECOLECTADA"
                assert db.execute(text("SELECT status, current_reports_count FROM containers")).one() == ("DISPONIBLE", 0)
                assert db.scalar(text("SELECT count(*) FROM container_citizen_reports")) == 0
            else:
                from sqlalchemy.exc import SQLAlchemyError
                expected = SQLAlchemyError if scenario == "db_error" else ContainerUnavailableError
                with pytest.raises(expected):
                    service.mark_container_emptied("C1")
                assert package.status == "REGISTRADA"
                if scenario != "missing":
                    assert db.scalar(text("SELECT current_reports_count FROM containers")) == 3
    finally:
        engine.dispose()

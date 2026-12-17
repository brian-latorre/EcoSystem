from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import get_db
from app.main import app
from app.modules.auth import seed as auth_seed
from app.modules.auth.models import User
from app.modules.containers import seed as containers_seed
from app.modules.containers.models import ContainerCitizenReport, ContainerFullEvent
from app.modules.drop_and_go.models import CitizenAlertNotification, DropAndGoRequest
from app.modules.governance import seed as governance_seed
from app.modules.governance.models import MaterialPointMultiplier, SystemParameterPolicy
from app.modules.plant.models import PlantProcessingRecord
from app.modules.rewards import seed as rewards_seed
from app.modules.rewards.models import RewardItem, RewardRedemption, WalletTransaction


def _build_demo_sqlite_session():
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
        RewardItem.__table__,
        RewardRedemption.__table__,
        WalletTransaction.__table__,
    ):
        table.create(bind=engine)

    return sessionmaker(autocommit=False, autoflush=False, bind=engine)


def test_demo_end_to_end_flow_from_seeded_container_to_coupon_validation(monkeypatch):
    TestingSession = _build_demo_sqlite_session()

    monkeypatch.setattr(auth_seed, "SessionLocal", TestingSession)
    monkeypatch.setattr(containers_seed, "SessionLocal", TestingSession)
    monkeypatch.setattr(governance_seed, "SessionLocal", TestingSession)
    monkeypatch.setattr(rewards_seed, "SessionLocal", TestingSession)

    # Ejecutar semillas dos veces para confirmar idempotencia
    for _ in range(2):
        auth_seed.run_seed()
        containers_seed.run_seed()
        governance_seed.run_seed()
        rewards_seed.run_seed()

    def override_get_db():
        session = TestingSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)

    try:
        # Verificar estado inicial calibrado de CONT-RIMAC-04 (2/3 reportes, sin voto de ciudadano@rimac.pe)
        with TestingSession() as db:
            citizen = db.scalar(select(User).where(User.email == "ciudadano@rimac.pe"))
            assert citizen is not None
            assert citizen.eco_points_balance == 50

            c4 = db.execute(
                text(
                    "SELECT id, status, current_reports_count FROM containers WHERE code = 'CONT-RIMAC-04'"
                )
            ).first()
            assert c4 is not None
            c4_id, c4_status, c4_reports = c4
            assert c4_status == "DISPONIBLE"
            assert c4_reports == 2

            votes_count = db.scalar(
                select(func.count()).select_from(ContainerCitizenReport).where(
                    ContainerCitizenReport.container_id == c4_id
                )
            )
            assert votes_count == 2
            citizen_vote = db.scalar(
                select(ContainerCitizenReport).where(
                    ContainerCitizenReport.container_id == c4_id,
                    ContainerCitizenReport.citizen_id == citizen.id,
                )
            )
            assert citizen_vote is None

        # Paso 1: Vecino inicia sesión, registra bolsa en CONT-RIMAC-04 y lo reporta lleno (2 -> 3 -> LLENO)
        cit_login = client.post(
            "/api/v1/auth/login",
            json={"email": "ciudadano@rimac.pe", "password": "eco2026", "expected_role": "CIUDADANO"},
        )
        assert cit_login.status_code == 200
        cit_data = cit_login.json()
        cit_headers = {"Authorization": f"Bearer {cit_data['access_token']}"}

        bag_res = client.post(
            "/api/v1/drop-and-go/requests",
            headers=cit_headers,
            json={
                "citizen_id": cit_data["user_id"],
                "container_code": "CONT-RIMAC-04",
                "material_type": "PLASTICO",
                "weight_range_declared": "5-10kg",
                "zone_sector": cit_data["zone_sector"],
            },
        )
        assert bag_res.status_code == 201
        package_code = bag_res.json()["package_code"]
        assert bag_res.json()["status"] == "REGISTRADA"

        rep_res = client.post(
            f"/api/v1/containers/{c4_id}/report-full",
            headers=cit_headers,
            json={"citizen_id": cit_data["user_id"]},
        )
        assert rep_res.status_code == 200
        rep_body = rep_res.json()
        assert rep_body["container_code"] == "CONT-RIMAC-04"
        assert rep_body["reports_registered"] == 3
        assert rep_body["threshold_required"] == 3
        assert rep_body["current_status"] == "LLENO"

        # Paso 2: Conductor inicia sesión y vacía CONT-RIMAC-04 -> bolsa pasa a RECOLECTADA
        drv_login = client.post(
            "/api/v1/auth/login",
            json={"email": "conductor@rimac.pe", "password": "eco2026", "expected_role": "CONDUCTOR"},
        )
        assert drv_login.status_code == 200
        drv_headers = {"Authorization": f"Bearer {drv_login.json()['access_token']}"}

        empty_res = client.post(
            "/api/v1/drop-and-go/containers/CONT-RIMAC-04/empty",
            headers=drv_headers,
        )
        assert empty_res.status_code == 200

        with TestingSession() as db:
            pkg = db.scalar(
                select(DropAndGoRequest).where(DropAndGoRequest.package_code == package_code)
            )
            assert pkg is not None
            assert pkg.status == "RECOLECTADA"
            remaining_votes = db.scalar(
                select(func.count()).select_from(ContainerCitizenReport).where(
                    ContainerCitizenReport.container_id == c4_id
                )
            )
            assert remaining_votes == 0

        # Paso 3: Operario inicia sesión, pesa 8 kg de plástico limpio -> +40 pts (saldo 90)
        op_login = client.post(
            "/api/v1/auth/login",
            json={"email": "operario@rimac.pe", "password": "eco2026", "expected_role": "OPERARIO"},
        )
        assert op_login.status_code == 200
        op_data = op_login.json()
        op_headers = {"Authorization": f"Bearer {op_data['access_token']}"}

        proc_res = client.post(
            f"/api/v1/plant/packages/{package_code}/process",
            headers=op_headers,
            json={
                "operator_id": op_data["user_id"],
                "verified_material": "PLASTICO",
                "verified_weight_kg": 8.0,
                "is_contaminated": False,
                "observations": "Plástico PET limpio",
            },
        )
        assert proc_res.status_code == 200
        proc_body = proc_res.json()
        assert proc_body["points_awarded"] == 40
        assert proc_body["citizen_new_balance"] == 90

        # Paso 4: Ciudadano canjea recompensa de 40 pts -> cupón EMITIDO
        catalog = client.get("/api/v1/rewards/catalog").json()
        bag_reward = next(item for item in catalog if item["code"] == "REW-ECO-BAG")
        assert bag_reward["points_cost"] == 40

        redeem_res = client.post(
            "/api/v1/rewards/redeem",
            headers=cit_headers,
            json={"reward_id": bag_reward["id"]},
        )
        assert redeem_res.status_code == 201
        coupon_code = redeem_res.json()["coupon_code"]
        assert redeem_res.json()["remaining_balance"] == 50

        # Paso 5: Admin consulta (EMITIDO), valida (200 ENTREGADO), vuelve a consultar (ENTREGADO) y reintenta validar (409)
        adm_login = client.post(
            "/api/v1/auth/login",
            json={"email": "admin@rimac.pe", "password": "eco2026", "expected_role": "ADMIN"},
        )
        assert adm_login.status_code == 200
        adm_headers = {"Authorization": f"Bearer {adm_login.json()['access_token']}"}

        lookup_before = client.get(
            f"/api/v1/rewards/redemptions/{coupon_code}",
            headers=adm_headers,
        )
        assert lookup_before.status_code == 200
        assert lookup_before.json()["status"] == "EMITIDO"

        val_first = client.post(
            f"/api/v1/rewards/redemptions/{coupon_code}/validate",
            headers=adm_headers,
        )
        assert val_first.status_code == 200
        assert val_first.json()["status"] == "ENTREGADO"

        lookup_after = client.get(
            f"/api/v1/rewards/redemptions/{coupon_code}",
            headers=adm_headers,
        )
        assert lookup_after.status_code == 200
        assert lookup_after.json()["status"] == "ENTREGADO"

        val_second = client.post(
            f"/api/v1/rewards/redemptions/{coupon_code}/validate",
            headers=adm_headers,
        )
        assert val_second.status_code == 409
    finally:
        app.dependency_overrides.clear()

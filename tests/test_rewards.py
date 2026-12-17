from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import get_db
from app.main import app
from app.modules.auth.models import User, UserRole
from app.modules.auth.security import create_access_token
from app.modules.drop_and_go.models import DropAndGoRequest
from app.modules.governance.models import MaterialPointMultiplier
from app.modules.plant.models import PlantProcessingRecord
from app.modules.rewards.models import RewardCategory, RewardItem, RewardRedemption, WalletTransaction
from app.modules.rewards.seed import INITIAL_REWARDS


def _setup_rewards_test_env():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    for table in (
        User.__table__,
        DropAndGoRequest.__table__,
        MaterialPointMultiplier.__table__,
        PlantProcessingRecord.__table__,
        RewardItem.__table__,
        RewardRedemption.__table__,
        WalletTransaction.__table__,
    ):
        table.create(bind=engine)

    db = TestingSession()
    citizen = User(
        full_name="María López",
        email="maria.rewards@rimac.pe",
        password_hash="hash",
        role=UserRole.CIUDADANO.value,
        zone_sector="Rímac Centro",
        eco_points_balance=100,
        is_active=True,
    )
    admin = User(
        full_name="Juan Admin",
        email="admin.rewards@rimac.pe",
        password_hash="hash",
        role=UserRole.ADMIN.value,
        zone_sector="Municipalidad",
        eco_points_balance=0,
        is_active=True,
    )
    db.add_all([citizen, admin])
    db.add(MaterialPointMultiplier(material_type="PLASTICO", points_per_kg=5, co2_saved_per_kg=1.45))
    db.flush()

    pkg = DropAndGoRequest(
        package_code="ECO-REW-001",
        citizen_id=citizen.id,
        container_code="CONT-RIMAC-01",
        material_type="PLASTICO",
        weight_range_declared="1-5kg",
        zone_sector="Rímac Centro",
        status="RECOLECTADA",
    )
    db.add(pkg)

    for item in INITIAL_REWARDS:
        db.add(
            RewardItem(
                code=item["code"],
                name=item["name"],
                description=item["description"],
                category=item["category"],
                points_cost=item["points_cost"],
                stock=item["stock"],
                is_active=True,
            )
        )
    db.commit()

    citizen_id = citizen.id
    admin_id = admin.id
    db.close()

    def override_get_db():
        session = TestingSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    citizen_token = create_access_token(citizen_id, UserRole.CIUDADANO.value, "maria.rewards@rimac.pe")
    admin_token = create_access_token(admin_id, UserRole.ADMIN.value, "admin.rewards@rimac.pe")
    return TestClient(app), TestingSession, citizen_token, admin_token, citizen_id


def test_catalog_listing_and_rbac_crud():
    client, _session_maker, citizen_token, admin_token, _citizen_id = _setup_rewards_test_env()
    try:
        public_res = client.get("/api/v1/rewards/catalog")
        assert public_res.status_code == 200
        assert len(public_res.json()) == len(INITIAL_REWARDS)

        new_payload = {
            "code": "REW-TEST-01",
            "name": "Maceta Reciclada Municipal",
            "description": "Maceta hecha con plástico reciclado",
            "category": RewardCategory.ECOLOGICO.value,
            "points_cost": 55,
            "stock": 20,
        }

        unauth_res = client.post("/api/v1/rewards/catalog", json=new_payload)
        assert unauth_res.status_code == 401

        forbidden_res = client.post(
            "/api/v1/rewards/catalog",
            json=new_payload,
            headers={"Authorization": f"Bearer {citizen_token}"},
        )
        assert forbidden_res.status_code == 403

        create_res = client.post(
            "/api/v1/rewards/catalog",
            json=new_payload,
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert create_res.status_code == 201
        created = create_res.json()
        assert created["code"] == "REW-TEST-01"
        reward_id = created["id"]

        patch_res = client.patch(
            f"/api/v1/rewards/catalog/{reward_id}",
            json={"points_cost": 65, "stock": 15},
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert patch_res.status_code == 200
        assert patch_res.json()["points_cost"] == 65
        assert patch_res.json()["stock"] == 15

        del_res = client.delete(
            f"/api/v1/rewards/catalog/{reward_id}",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert del_res.status_code == 200
        assert del_res.json()["is_active"] is False

        active_only = client.get("/api/v1/rewards/catalog").json()
        assert all(item["id"] != reward_id for item in active_only)

        with_inactive = client.get(
            "/api/v1/rewards/catalog?include_inactive=true",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert with_inactive.status_code == 200
        assert any(item["id"] == reward_id and not item["is_active"] for item in with_inactive.json())
    finally:
        app.dependency_overrides.clear()


def test_wallet_shows_plant_credits_and_redemption_debits():
    client, session_maker, citizen_token, admin_token, _citizen_id = _setup_rewards_test_env()
    try:
        # 1. Procesar paquete en planta: 4 kg * 5 pts/kg = 20 pts (saldo 100 -> 120)
        plant_res = client.post(
            "/api/v1/plant/packages/ECO-REW-001/process",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={
                "verified_weight_kg": 4.0,
                "verified_material": "PLASTICO",
                "is_contaminated": False,
                "operator_id": 1,
                "observations": "Botellas limpias",
            },
        )
        assert plant_res.status_code == 200
        assert plant_res.json()["points_awarded"] == 20
        assert plant_res.json()["citizen_new_balance"] == 120

        # 2. Canjear "Bolsa Ecológica Reutilizable" (40 pts, stock 150)
        catalog = client.get("/api/v1/rewards/catalog").json()
        bag = next(item for item in catalog if item["code"] == "REW-ECO-BAG")

        redeem_res = client.post(
            "/api/v1/rewards/redeem",
            json={"reward_id": bag["id"]},
            headers={"Authorization": f"Bearer {citizen_token}"},
        )
        assert redeem_res.status_code == 201
        redeem_data = redeem_res.json()
        assert redeem_data["coupon_code"].startswith("ECO-CANJE-")
        assert redeem_data["points_spent"] == 40
        assert redeem_data["remaining_balance"] == 80
        assert redeem_data["status"] == "EMITIDO"

        # Verificar reducción de stock en BD
        db = session_maker()
        updated_bag = db.scalar(select(RewardItem).where(RewardItem.id == bag["id"]))
        assert updated_bag.stock == 149
        db.close()

        # 3. Consultar billetera /wallet/me
        wallet_res = client.get(
            "/api/v1/rewards/wallet/me",
            headers={"Authorization": f"Bearer {citizen_token}"},
        )
        assert wallet_res.status_code == 200
        wallet = wallet_res.json()
        assert wallet["eco_points_balance"] == 80
        assert len(wallet["transactions"]) == 2
        assert wallet["transactions"][0]["transaction_type"] == "DEBITO"
        assert wallet["transactions"][0]["points_delta"] == -40
        assert wallet["transactions"][1]["transaction_type"] == "CREDITO"
        assert wallet["transactions"][1]["points_delta"] == 20
        assert wallet["transactions"][1]["reference_code"] == "ECO-REW-001"
        assert len(wallet["redemptions"]) == 1
        assert wallet["redemptions"][0]["coupon_code"] == redeem_data["coupon_code"]
    finally:
        app.dependency_overrides.clear()


def test_redeem_edge_cases_insufficient_points_out_of_stock_and_not_found():
    client, session_maker, citizen_token, _admin_token, _citizen_id = _setup_rewards_test_env()
    try:
        # Sin token -> 401
        assert client.get("/api/v1/rewards/wallet/me").status_code == 401
        assert client.post("/api/v1/rewards/redeem", json={"reward_id": 1}).status_code == 401

        catalog = client.get("/api/v1/rewards/catalog").json()
        arbitrios = next(item for item in catalog if item["code"] == "REW-ARB-10")  # 200 pts > 100 pts

        # Saldo insuficiente -> 409
        insuff_res = client.post(
            "/api/v1/rewards/redeem",
            json={"reward_id": arbitrios["id"]},
            headers={"Authorization": f"Bearer {citizen_token}"},
        )
        assert insuff_res.status_code == 409

        # Sin stock -> 409 y recompensa inactiva -> 404
        db = session_maker()
        compost = db.scalar(select(RewardItem).where(RewardItem.code == "REW-CMP-KIT"))
        compost.stock = 0
        compost_id = compost.id
        plant_item = db.scalar(select(RewardItem).where(RewardItem.code == "REW-ECO-PLT"))
        plant_item.is_active = False
        plant_item_id = plant_item.id
        db.commit()
        db.close()

        no_stock_res = client.post(
            "/api/v1/rewards/redeem",
            json={"reward_id": compost_id},
            headers={"Authorization": f"Bearer {citizen_token}"},
        )
        assert no_stock_res.status_code == 409

        inactive_res = client.post(
            "/api/v1/rewards/redeem",
            json={"reward_id": plant_item_id},
            headers={"Authorization": f"Bearer {citizen_token}"},
        )
        assert inactive_res.status_code == 404

        missing_res = client.post(
            "/api/v1/rewards/redeem",
            json={"reward_id": 99999},
            headers={"Authorization": f"Bearer {citizen_token}"},
        )
        assert missing_res.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_validate_coupon_success_and_double_use_conflict():
    client, _session_maker, citizen_token, admin_token, _citizen_id = _setup_rewards_test_env()
    try:
        catalog = client.get("/api/v1/rewards/catalog").json()
        bag = next(item for item in catalog if item["code"] == "REW-ECO-BAG")

        redeem_res = client.post(
            "/api/v1/rewards/redeem",
            json={"reward_id": bag["id"]},
            headers={"Authorization": f"Bearer {citizen_token}"},
        )
        assert redeem_res.status_code == 201
        coupon_code = redeem_res.json()["coupon_code"]

        # Sin token -> 401; ciudadano -> 403
        assert client.post(f"/api/v1/rewards/redemptions/{coupon_code}/validate").status_code == 401
        assert (
            client.post(
                f"/api/v1/rewards/redemptions/{coupon_code}/validate",
                headers={"Authorization": f"Bearer {citizen_token}"},
            ).status_code
            == 403
        )

        # Primera validación por SUPERVISOR -> 200 ENTREGADO
        sup_token = create_access_token(77, UserRole.SUPERVISOR.value, "sup@rimac.pe")
        val_res = client.post(
            f"/api/v1/rewards/redemptions/{coupon_code}/validate",
            headers={"Authorization": f"Bearer {sup_token}"},
        )
        assert val_res.status_code == 200
        body = val_res.json()
        assert body["coupon_code"] == coupon_code
        assert body["reward_name"] == bag["name"]
        assert body["status"] == "ENTREGADO"

        # Segunda validación -> 409 Conflict
        dup_res = client.post(
            f"/api/v1/rewards/redemptions/{coupon_code}/validate",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert dup_res.status_code == 409

        # Cupón inexistente -> 404
        not_found_res = client.post(
            "/api/v1/rewards/redemptions/ECO-CANJE-NOEXISTE/validate",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert not_found_res.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_wallet_and_redeem_require_citizen_and_ignore_foreign_identity():
    client, sessions, token, admin_token, citizen_id = _setup_rewards_test_env()
    try:
        wallet = "/api/v1/rewards/wallet/me"
        redeem = "/api/v1/rewards/redeem"
        admin = {"Authorization": f"Bearer {admin_token}"}
        assert client.get(wallet, headers=admin).status_code == 403
        assert client.post(redeem, json={"reward_id": 1}, headers=admin).status_code == 403

        with sessions() as db:
            other = User(full_name="Otro", email="otro@example.org", password_hash="test",
                         role=UserRole.CIUDADANO.value, eco_points_balance=500)
            db.add(other)
            db.commit()
            other_id = other.id
            other_token = create_access_token(other_id, other.role, other.email)

        headers = {"Authorization": f"Bearer {token}"}
        bag = next(r for r in client.get("/api/v1/rewards/catalog").json()
                   if r["code"] == "REW-ECO-BAG")
        response = client.post(f"{redeem}?user_id={other_id}", headers=headers,
                               json={"reward_id": bag["id"]})
        assert response.status_code == 201
        mine = client.get(f"{wallet}?user_id={other_id}", headers=headers).json()
        assert mine["user_id"] == citizen_id
        assert mine["redemptions"][0]["coupon_code"] == response.json()["coupon_code"]
        theirs = client.get(wallet, headers={"Authorization": f"Bearer {other_token}"}).json()
        assert theirs["eco_points_balance"] == 500
        assert theirs["redemptions"] == theirs["transactions"] == []
    finally:
        app.dependency_overrides.clear()


def test_get_redemption_coupon_status_is_readonly_and_enforces_rbac():
    client, sessions, citizen_token, admin_token, _citizen_id = _setup_rewards_test_env()
    try:
        catalog = client.get("/api/v1/rewards/catalog").json()
        bag = next(item for item in catalog if item["code"] == "REW-ECO-BAG")

        redeem_res = client.post(
            "/api/v1/rewards/redeem",
            json={"reward_id": bag["id"]},
            headers={"Authorization": f"Bearer {citizen_token}"},
        )
        assert redeem_res.status_code == 201
        coupon_code = redeem_res.json()["coupon_code"]

        # Sin token -> 401; ciudadano -> 403; inexistente -> 404
        assert client.get(f"/api/v1/rewards/redemptions/{coupon_code}").status_code == 401
        assert (
            client.get(
                f"/api/v1/rewards/redemptions/{coupon_code}",
                headers={"Authorization": f"Bearer {citizen_token}"},
            ).status_code
            == 403
        )
        assert (
            client.get(
                "/api/v1/rewards/redemptions/ECO-CANJE-INEXISTENTE",
                headers={"Authorization": f"Bearer {admin_token}"},
            ).status_code
            == 404
        )

        # Consulta de solo lectura por ADMIN, COORDINADOR y SUPERVISOR
        coord_token = create_access_token(76, UserRole.COORDINADOR.value, "coord@rimac.pe")
        sup_token = create_access_token(77, UserRole.SUPERVISOR.value, "sup@rimac.pe")
        for token in (admin_token, coord_token, sup_token):
            res = client.get(
                f"/api/v1/rewards/redemptions/{coupon_code}",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert res.status_code == 200
            body = res.json()
            assert body["coupon_code"] == coupon_code
            assert body["reward_name"] == bag["name"]
            assert body["points_spent"] == bag["points_cost"]
            assert body["status"] == "EMITIDO"
            assert body["created_at"]

        # Confirmar que la consulta no alteró el estado en base de datos
        with sessions() as db:
            row = db.scalar(
                select(RewardRedemption).where(RewardRedemption.coupon_code == coupon_code)
            )
            assert row is not None
            assert row.status == "EMITIDO"

        # Tras validar, la consulta refleja ENTREGADO
        val_res = client.post(
            f"/api/v1/rewards/redemptions/{coupon_code}/validate",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert val_res.status_code == 200
        after_res = client.get(
            f"/api/v1/rewards/redemptions/{coupon_code}",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert after_res.status_code == 200
        assert after_res.json()["status"] == "ENTREGADO"
    finally:
        app.dependency_overrides.clear()

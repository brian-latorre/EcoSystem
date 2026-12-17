"""Carreras reales en un esquema exclusivo de ecosystem_test_db."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from app.core.config import get_settings
from app.core.database import Base
from app.modules.auth.models import User
from app.modules.drop_and_go.models import DropAndGoRequest
from app.modules.governance.models import MaterialPointMultiplier
from app.modules.plant.models import PlantProcessingRecord
from app.modules.plant.repository import PlantRepository
from app.modules.plant.schemas import PlantProcessInput
from app.modules.plant.service import PackageAlreadyProcessedError, PlantService
from app.modules.rewards.models import RewardItem, RewardRedemption, WalletTransaction
from app.modules.rewards.repository import RewardRepository
from app.modules.rewards.service import (
    CouponAlreadyUsedError, InsufficientPointsError, OutOfStockError, RewardService,
)


@pytest.fixture
def sessions():
    url = make_url(get_settings().DATABASE_URL).set(database="ecosystem_test_db")
    if url.database != "ecosystem_test_db" or url.get_backend_name() != "postgresql":
        pytest.fail("Se requiere PostgreSQL en ecosystem_test_db")
    schema = "rewards_" + uuid4().hex
    engine = create_engine(url, connect_args={"options": "-c lock_timeout=5000"})
    with engine.begin() as conn:
        conn.execute(CreateSchema(schema))
    try:
        scoped = engine.execution_options(schema_translate_map={None: schema})
        models = (User, RewardItem, RewardRedemption, WalletTransaction,
                  DropAndGoRequest, MaterialPointMultiplier, PlantProcessingRecord)
        Base.metadata.create_all(scoped, tables=[m.__table__ for m in models])
        factory = sessionmaker(scoped, autoflush=False)
        with factory.begin() as db:
            for i in (1, 2):
                db.add(User(id=i, full_name="Test", email=f"{i}@example.org",
                            password_hash="test", eco_points_balance=40))
                db.add(RewardItem(id=i, code=f"R{i}", name="Bolsa", category="ECOLOGICO",
                                  points_cost=40, stock=1))
            db.add(MaterialPointMultiplier(material_type="PLASTICO", points_per_kg=5))
            db.add(DropAndGoRequest(package_code="P1", citizen_id=1, container_code="C1",
                                    material_type="PLASTICO", weight_range_declared="1-2",
                                    status="RECOLECTADO"))
        yield factory
    finally:
        with engine.begin() as conn:
            conn.execute(DropSchema(schema, cascade=True))
        engine.dispose()


def race(sessions, first, second):
    ready = Barrier(2, timeout=10)

    def run(action):
        with sessions() as db:
            # Ambas sesiones conservan la misma vista inicial en la caché ORM.
            cached = [db.scalars(select(model)).all() for model in
                      (User, RewardItem, RewardRedemption, DropAndGoRequest)]
            assert cached[0]
            ready.wait()
            try:
                return action(db)
            except (OutOfStockError, InsufficientPointsError, CouponAlreadyUsedError,
                    PackageAlreadyProcessedError) as exc:
                return type(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(run, (first, second)))


def redeem(user, item):
    return lambda db: RewardService(RewardRepository(db)).redeem_reward(user, item)


@pytest.mark.parametrize("user,item,error", [
    (2, 1, OutOfStockError),
    (1, 2, InsufficientPointsError),
])
def test_only_one_debit(sessions, user, item, error):
    results = race(sessions, redeem(1, 1), redeem(user, item))
    assert results.count(error) == 1
    with sessions() as db:
        coupon = db.scalars(select(RewardRedemption)).one()
        debit = db.scalars(select(WalletTransaction)).one()
        assert (debit.user_id, debit.reference_code) == (coupon.user_id, coupon.coupon_code)
        assert (debit.points_delta, debit.balance_after) == (-40, 0)
        assert db.get(User, coupon.user_id).eco_points_balance == 0
        assert db.get(User, 3 - coupon.user_id).eco_points_balance == 40
        assert db.get(RewardItem, coupon.reward_id).stock == 0
        assert db.get(RewardItem, 3 - coupon.reward_id).stock == 1


def test_single_delivery(sessions):
    with sessions() as db:
        code = redeem(1, 1)(db).coupon_code

    def deliver(db):
        return RewardService(RewardRepository(db)).validate_redemption_coupon(code).status

    results = race(sessions, deliver, deliver)
    assert results.count(CouponAlreadyUsedError) == results.count("ENTREGADO") == 1


def credit(db):
    payload = PlantProcessInput(verified_weight_kg=2, verified_material="PLASTICO")
    return PlantService(PlantRepository(db)).process_package("P1", payload).points_awarded


def test_plant_credit_and_redemption(sessions):
    earned, redeemed = race(sessions, credit, redeem(1, 1))
    assert earned == 10
    assert redeemed.points_spent == 40
    with sessions() as db:
        assert db.get(User, 1).eco_points_balance == 10
        assert sorted(db.scalars(select(WalletTransaction.points_delta))) == [-40, 10]


def test_single_plant_credit(sessions):
    results = race(sessions, credit, credit)
    assert results.count(PackageAlreadyProcessedError) == results.count(10) == 1
    with sessions() as db:
        assert db.get(User, 1).eco_points_balance == 50
        assert db.scalars(select(WalletTransaction.points_delta)).one() == 10


def test_duplicate_coupon_rolls_back_entire_redemption(sessions):
    with sessions() as db, patch("app.modules.rewards.service.uuid") as generator:
        generator.uuid4.return_value = uuid4()
        original = redeem(1, 1)(db)
        with pytest.raises(IntegrityError) as failure:
            redeem(2, 2)(db)
        assert failure.value.orig.pgcode == "23505"
        assert not db.in_transaction()
        assert db.get(User, 2).eco_points_balance == 40
        assert db.get(RewardItem, 2).stock == 1
        assert db.scalars(select(RewardRedemption.coupon_code)).one() == original.coupon_code
        assert db.scalars(select(WalletTransaction.user_id)).one() == 1

from contextlib import contextmanager
from typing import List, Optional, Tuple
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.modules.auth.models import User
from app.modules.rewards.models import (
    RedemptionStatus,
    RewardItem,
    RewardRedemption,
    WalletTransaction,
    WalletTransactionType,
)


class RewardRepository:
    def __init__(self, db: Session):
        self._db = db

    @contextmanager
    def transaction(self):
        """Mantiene los bloqueos hasta validar y construir la respuesta."""
        try:
            yield
            self._db.commit()
        except Exception:
            self._db.rollback()
            raise

    def lock_user(self, user_id: int) -> Optional[User]:
        return self._db.get(User, user_id, with_for_update=True, populate_existing=True)

    def lock_reward(self, reward_id: int) -> Optional[RewardItem]:
        return self._db.get(RewardItem, reward_id, with_for_update=True, populate_existing=True)

    def list_catalog(self, include_inactive: bool = False) -> List[RewardItem]:
        stmt = select(RewardItem)
        if not include_inactive:
            stmt = stmt.where(RewardItem.is_active.is_(True))
        stmt = stmt.order_by(RewardItem.points_cost.asc(), RewardItem.id.asc())
        return list(self._db.scalars(stmt).all())

    def get_reward_by_id(self, reward_id: int) -> Optional[RewardItem]:
        return self._db.get(RewardItem, reward_id)

    def get_reward_by_code(self, code: str) -> Optional[RewardItem]:
        normalized = code.strip().upper()
        stmt = select(RewardItem).where(RewardItem.code == normalized)
        return self._db.scalar(stmt)

    def create_reward(self, reward: RewardItem) -> RewardItem:
        self._db.add(reward)
        self._db.commit()
        self._db.refresh(reward)
        return reward

    def update_reward(self, reward: RewardItem, updates: dict) -> RewardItem:
        for key, value in updates.items():
            setattr(reward, key, value)
        self._db.commit()
        self._db.refresh(reward)
        return reward

    def soft_delete_reward(self, reward: RewardItem) -> RewardItem:
        reward.is_active = False
        self._db.commit()
        self._db.refresh(reward)
        return reward

    def get_user(self, user_id: int) -> Optional[User]:
        return self._db.get(User, user_id)

    def list_wallet_transactions(self, user_id: int) -> List[WalletTransaction]:
        stmt = (
            select(WalletTransaction)
            .where(WalletTransaction.user_id == user_id)
            .order_by(WalletTransaction.created_at.desc(), WalletTransaction.id.desc())
        )
        return list(self._db.scalars(stmt).all())

    def list_user_redemptions(self, user_id: int) -> List[RewardRedemption]:
        stmt = (
            select(RewardRedemption)
            .where(RewardRedemption.user_id == user_id)
            .order_by(RewardRedemption.created_at.desc(), RewardRedemption.id.desc())
        )
        return list(self._db.scalars(stmt).all())

    def get_redemption_by_coupon(self, coupon_code: str) -> Optional[RewardRedemption]:
        normalized = coupon_code.strip().upper()
        stmt = select(RewardRedemption).where(RewardRedemption.coupon_code == normalized)
        return self._db.scalar(stmt)

    def lock_redemption_by_coupon(self, coupon_code: str) -> Optional[RewardRedemption]:
        normalized = coupon_code.strip().upper()
        stmt = select(RewardRedemption).where(RewardRedemption.coupon_code == normalized)
        return self._db.scalar(stmt.with_for_update().execution_options(populate_existing=True))

    def mark_redemption_delivered(self, redemption: RewardRedemption) -> RewardRedemption:
        redemption.status = RedemptionStatus.ENTREGADO.value
        self._db.flush()
        return redemption

    def add_wallet_transaction(
        self,
        user_id: int,
        transaction_type: WalletTransactionType,
        points_delta: int,
        balance_after: int,
        reference_code: str,
        description: str,
        commit: bool = True,
    ) -> WalletTransaction:
        tx = WalletTransaction(
            user_id=user_id,
            transaction_type=transaction_type.value,
            points_delta=points_delta,
            balance_after=balance_after,
            reference_code=reference_code,
            description=description,
        )
        self._db.add(tx)
        if commit:
            self._db.commit()
            self._db.refresh(tx)
        return tx

    def execute_atomic_redemption(
        self,
        user: User,
        reward: RewardItem,
        coupon_code: str,
    ) -> Tuple[RewardRedemption, RewardItem, int]:
        """Descuenta saldo y stock, emite cupón y registra débito en un único commit."""
        user.eco_points_balance -= reward.points_cost
        reward.stock -= 1

        redemption = RewardRedemption(
            coupon_code=coupon_code,
            user_id=user.id,
            reward_id=reward.id,
            points_spent=reward.points_cost,
            status=RedemptionStatus.EMITIDO.value,
        )
        self._db.add(redemption)

        self.add_wallet_transaction(
            user_id=user.id,
            transaction_type=WalletTransactionType.DEBITO,
            points_delta=-reward.points_cost,
            balance_after=user.eco_points_balance,
            reference_code=coupon_code,
            description=f"Canje de recompensa: {reward.name}",
            commit=False,
        )

        self._db.flush()
        return redemption, reward, user.eco_points_balance

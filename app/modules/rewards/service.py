import uuid
from typing import List
from app.modules.rewards.models import RewardItem
from app.modules.rewards.repository import RewardRepository
from app.modules.rewards.schemas import (
    RedeemResponse,
    RewardCreateInput,
    RewardItemResponse,
    RewardRedemptionResponse,
    RewardUpdateInput,
    WalletSummaryResponse,
    WalletTransactionResponse,
)


class RewardDomainError(Exception):
    pass


class RewardNotFoundError(RewardDomainError):
    pass


class OutOfStockError(RewardDomainError):
    pass


class InsufficientPointsError(RewardDomainError):
    pass


class RewardAlreadyExistsError(RewardDomainError):
    pass


class WalletUserNotFoundError(RewardDomainError):
    pass


class RewardService:
    def __init__(self, repository: RewardRepository):
        self._repository = repository

    def list_catalog(self, include_inactive: bool = False) -> List[RewardItem]:
        return self._repository.list_catalog(include_inactive=include_inactive)

    def create_reward(self, payload: RewardCreateInput) -> RewardItem:
        existing = self._repository.get_reward_by_code(payload.code)
        if existing:
            raise RewardAlreadyExistsError(
                f"Ya existe una recompensa con el código {payload.code}"
            )
        reward = RewardItem(
            code=payload.code,
            name=payload.name,
            description=payload.description,
            category=payload.category.value,
            points_cost=payload.points_cost,
            stock=payload.stock,
            is_active=payload.is_active,
        )
        return self._repository.create_reward(reward)

    def update_reward(self, reward_id: int, payload: RewardUpdateInput) -> RewardItem:
        reward = self._repository.get_reward_by_id(reward_id)
        if not reward:
            raise RewardNotFoundError(f"Recompensa {reward_id} no encontrada")

        updates = payload.model_dump(exclude_unset=True)
        if "category" in updates and updates["category"] is not None:
            updates["category"] = updates["category"].value
        if "name" in updates and updates["name"] is not None:
            updates["name"] = updates["name"].strip()
        return self._repository.update_reward(reward, updates)

    def delete_reward(self, reward_id: int) -> RewardItem:
        reward = self._repository.get_reward_by_id(reward_id)
        if not reward:
            raise RewardNotFoundError(f"Recompensa {reward_id} no encontrada")
        return self._repository.soft_delete_reward(reward)

    def get_wallet_summary(self, user_id: int) -> WalletSummaryResponse:
        user = self._repository.get_user(user_id)
        if not user:
            raise WalletUserNotFoundError(f"Usuario {user_id} no encontrado")
        transactions = self._repository.list_wallet_transactions(user_id)
        redemptions = self._repository.list_user_redemptions(user_id)
        return WalletSummaryResponse(
            user_id=user.id,
            eco_points_balance=user.eco_points_balance,
            transactions=[WalletTransactionResponse.model_validate(tx) for tx in transactions],
            redemptions=[RewardRedemptionResponse.model_validate(r) for r in redemptions],
        )

    def redeem_reward(self, user_id: int, reward_id: int) -> RedeemResponse:
        user = self._repository.get_user(user_id)
        if not user:
            raise WalletUserNotFoundError(f"Usuario {user_id} no encontrado")

        reward = self._repository.get_reward_by_id(reward_id)
        if not reward or not reward.is_active:
            raise RewardNotFoundError(f"Recompensa {reward_id} no encontrada o inactiva")

        if reward.stock <= 0:
            raise OutOfStockError(f"La recompensa {reward.code} no tiene stock disponible")

        if user.eco_points_balance < reward.points_cost:
            raise InsufficientPointsError(
                f"Saldo insuficiente: tienes {user.eco_points_balance} pts y necesitas {reward.points_cost} pts"
            )

        coupon_code = f"ECO-CANJE-{uuid.uuid4().hex[:6].upper()}"
        redemption, updated_reward, remaining_balance = self._repository.execute_atomic_redemption(
            user=user,
            reward=reward,
            coupon_code=coupon_code,
        )
        return RedeemResponse(
            coupon_code=redemption.coupon_code,
            reward_id=updated_reward.id,
            reward_code=updated_reward.code,
            reward_name=updated_reward.name,
            points_spent=redemption.points_spent,
            remaining_balance=remaining_balance,
            status=redemption.status,
            created_at=redemption.created_at,
        )

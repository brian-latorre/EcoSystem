import uuid
from typing import List
from app.modules.rewards.models import RedemptionStatus, RewardItem
from app.modules.rewards.repository import RewardRepository
from app.modules.rewards.schemas import (
    CouponValidationResponse,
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


class RedemptionNotFoundError(RewardDomainError):
    pass


class CouponAlreadyUsedError(RewardDomainError):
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
        with self._repository.transaction():
            user = self._repository.lock_user(user_id)
            if not user:
                raise WalletUserNotFoundError(f"Usuario {user_id} no encontrado")

            reward = self._repository.lock_reward(reward_id)
            if not reward or not reward.is_active:
                raise RewardNotFoundError(f"Recompensa {reward_id} no encontrada o inactiva")

            if reward.stock <= 0:
                raise OutOfStockError(f"La recompensa {reward.code} no tiene stock disponible")

            if user.eco_points_balance < reward.points_cost:
                raise InsufficientPointsError(
                    f"Saldo insuficiente: tienes {user.eco_points_balance} pts y necesitas {reward.points_cost} pts"
                )

            coupon_code = f"ECO-CANJE-{uuid.uuid4().hex[:16].upper()}"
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

    def get_redemption_coupon_status(self, coupon_code: str) -> CouponValidationResponse:
        redemption = self._repository.get_redemption_by_coupon(coupon_code)
        if not redemption:
            raise RedemptionNotFoundError(f"Cupón {coupon_code} no encontrado")
        reward = self._repository.get_reward_by_id(redemption.reward_id)
        reward_name = reward.name if reward else "Beneficio municipal"
        return CouponValidationResponse(
            coupon_code=redemption.coupon_code,
            reward_id=redemption.reward_id,
            reward_name=reward_name,
            points_spent=redemption.points_spent,
            status=redemption.status,
            created_at=redemption.created_at,
        )

    def validate_redemption_coupon(self, coupon_code: str) -> CouponValidationResponse:
        with self._repository.transaction():
            redemption = self._repository.lock_redemption_by_coupon(coupon_code)
            if not redemption:
                raise RedemptionNotFoundError(f"Cupón {coupon_code} no encontrado")
            if redemption.status in (
                RedemptionStatus.ENTREGADO.value,
                RedemptionStatus.ANULADO.value,
            ) or redemption.status != RedemptionStatus.EMITIDO.value:
                raise CouponAlreadyUsedError("El cupón ya fue utilizado o anulado")

            updated = self._repository.mark_redemption_delivered(redemption)
            reward = self._repository.get_reward_by_id(updated.reward_id)
            reward_name = reward.name if reward else "Beneficio municipal"
            return CouponValidationResponse(
                coupon_code=updated.coupon_code,
                reward_id=updated.reward_id,
                reward_name=reward_name,
                points_spent=updated.points_spent,
                status=updated.status,
                created_at=updated.created_at,
            )

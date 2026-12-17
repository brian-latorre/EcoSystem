from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.modules.rewards.models import RewardCategory


class RewardCreateInput(BaseModel):
    code: str = Field(..., min_length=3, max_length=50)
    name: str = Field(..., min_length=3, max_length=150)
    description: str = Field("", max_length=500)
    category: RewardCategory
    points_cost: int = Field(..., gt=0)
    stock: int = Field(..., ge=0)
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not cleaned:
            raise ValueError("El código de recompensa es obligatorio")
        return cleaned

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("El nombre de recompensa es obligatorio")
        return cleaned


class RewardUpdateInput(BaseModel):
    name: Optional[str] = Field(default=None, min_length=3, max_length=150)
    description: Optional[str] = Field(default=None, max_length=500)
    category: Optional[RewardCategory] = None
    points_cost: Optional[int] = Field(default=None, gt=0)
    stock: Optional[int] = Field(default=None, ge=0)
    is_active: Optional[bool] = None


class RewardItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: str
    category: str
    points_cost: int
    stock: int
    is_active: bool
    created_at: datetime


class RedeemRequest(BaseModel):
    reward_id: int = Field(..., gt=0)


class RedeemResponse(BaseModel):
    coupon_code: str
    reward_id: int
    reward_code: str
    reward_name: str
    points_spent: int
    remaining_balance: int
    status: str
    created_at: datetime


class WalletTransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    transaction_type: str
    points_delta: int
    balance_after: int
    reference_code: str
    description: str
    created_at: datetime


class RewardRedemptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    coupon_code: str
    reward_id: int
    points_spent: int
    status: str
    created_at: datetime


class WalletSummaryResponse(BaseModel):
    user_id: int
    eco_points_balance: int
    transactions: List[WalletTransactionResponse]
    redemptions: List[RewardRedemptionResponse]


class CouponValidationResponse(BaseModel):
    coupon_code: str
    reward_id: int
    reward_name: str
    points_spent: int
    status: str
    created_at: datetime

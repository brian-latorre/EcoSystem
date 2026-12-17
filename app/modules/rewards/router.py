from typing import Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.modules.auth.dependencies import bearer_scheme, require_roles
from app.modules.auth.models import UserRole
from app.modules.auth.security import decode_access_token
from app.modules.rewards.repository import RewardRepository
from app.modules.rewards.schemas import (
    CouponValidationResponse,
    RedeemRequest,
    RedeemResponse,
    RewardCreateInput,
    RewardItemResponse,
    RewardUpdateInput,
    WalletSummaryResponse,
)
from app.modules.rewards.service import (
    CouponAlreadyUsedError,
    InsufficientPointsError,
    OutOfStockError,
    RedemptionNotFoundError,
    RewardAlreadyExistsError,
    RewardNotFoundError,
    RewardService,
    WalletUserNotFoundError,
)

ADMIN_CATALOG_ROLES = {"ADMIN", "COORDINADOR", "SUPERVISOR"}

router = APIRouter(
    prefix="/rewards",
    tags=["Billetera Ecológica y Recompensas (HU-005 / HU-006 / HU-020)"],
)


def get_reward_service(db: Session = Depends(get_db)) -> RewardService:
    return RewardService(RewardRepository(db))


def _extract_claims(
    credentials: Optional[HTTPAuthorizationCredentials],
) -> Dict:
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials.strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token Bearer requerido",
        )
    token = credentials.credentials.strip()
    try:
        return decode_access_token(token)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc


def get_current_user_claims(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> Dict:
    return _extract_claims(credentials)


def require_catalog_admin(
    claims: Dict = Depends(get_current_user_claims),
) -> Dict:
    if claims.get("role") not in ADMIN_CATALOG_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acceso denegado: requiere rol ADMIN, COORDINADOR o SUPERVISOR",
        )
    return claims


@router.get("/catalog", response_model=List[RewardItemResponse])
def list_rewards_catalog(
    include_inactive: bool = Query(default=False),
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    service: RewardService = Depends(get_reward_service),
):
    if include_inactive:
        claims = _extract_claims(credentials)
        if claims.get("role") not in ADMIN_CATALOG_ROLES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Acceso denegado para consultar recompensas inactivas",
            )
    return service.list_catalog(include_inactive=include_inactive)


@router.post(
    "/catalog",
    response_model=RewardItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_reward_item(
    payload: RewardCreateInput,
    _claims: Dict = Depends(require_catalog_admin),
    service: RewardService = Depends(get_reward_service),
):
    try:
        return service.create_reward(payload)
    except RewardAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.patch("/catalog/{reward_id}", response_model=RewardItemResponse)
def update_reward_item(
    reward_id: int,
    payload: RewardUpdateInput,
    _claims: Dict = Depends(require_catalog_admin),
    service: RewardService = Depends(get_reward_service),
):
    try:
        return service.update_reward(reward_id, payload)
    except RewardNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.delete("/catalog/{reward_id}", response_model=RewardItemResponse)
def delete_reward_item(
    reward_id: int,
    _claims: Dict = Depends(require_catalog_admin),
    service: RewardService = Depends(get_reward_service),
):
    try:
        return service.delete_reward(reward_id)
    except RewardNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.get("/wallet/me", response_model=WalletSummaryResponse)
def get_my_wallet(
    claims: Dict = Depends(require_roles(UserRole.CIUDADANO)),
    service: RewardService = Depends(get_reward_service),
):
    try:
        user_id = claims["user_id"]
        return service.get_wallet_summary(user_id)
    except WalletUserNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.post(
    "/redeem",
    response_model=RedeemResponse,
    status_code=status.HTTP_201_CREATED,
)
def redeem_reward_item(
    payload: RedeemRequest,
    claims: Dict = Depends(require_roles(UserRole.CIUDADANO)),
    service: RewardService = Depends(get_reward_service),
):
    try:
        user_id = claims["user_id"]
        return service.redeem_reward(user_id=user_id, reward_id=payload.reward_id)
    except (RewardNotFoundError, WalletUserNotFoundError) as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (OutOfStockError, InsufficientPointsError) as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.get(
    "/redemptions/{coupon_code}",
    response_model=CouponValidationResponse,
)
def get_redemption_coupon_status(
    coupon_code: str,
    _claims: Dict = Depends(require_catalog_admin),
    service: RewardService = Depends(get_reward_service),
):
    try:
        return service.get_redemption_coupon_status(coupon_code)
    except RedemptionNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.post(
    "/redemptions/{coupon_code}/validate",
    response_model=CouponValidationResponse,
)
def validate_redemption_coupon(
    coupon_code: str,
    _claims: Dict = Depends(require_catalog_admin),
    service: RewardService = Depends(get_reward_service),
):
    try:
        return service.validate_redemption_coupon(coupon_code)
    except RedemptionNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except CouponAlreadyUsedError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

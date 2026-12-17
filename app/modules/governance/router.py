from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.modules.auth.dependencies import get_current_user, require_roles
from app.modules.auth.models import UserRole
from app.modules.governance.schemas import (
    DashboardSummaryResponse,
    MultiplierCreateInput,
    ParameterUpdateInput,
    StaffCreateInput,
    StaffMemberResponse,
)
from app.modules.governance.service import (
    GovernanceService,
    InvalidStaffRoleError,
    StaffEmailConflictError,
    StaffNotFoundError,
)

router = APIRouter(
    prefix="/governance",
    tags=["Gobernanza y Politicas de Negocio (HU-017 / HU-018)"],
)

ADMIN_ONLY = (UserRole.ADMIN,)
MUNICIPAL_ROLES = (UserRole.ADMIN, UserRole.COORDINADOR, UserRole.SUPERVISOR)


def get_governance_service(db: Session = Depends(get_db)) -> GovernanceService:
    return GovernanceService(db)


@router.get("/dashboard/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    service: GovernanceService = Depends(get_governance_service),
    _: dict = Depends(require_roles(*MUNICIPAL_ROLES)),
):
    return service.get_dashboard_summary()


@router.get("/policies")
def list_business_policies(
    service: GovernanceService = Depends(get_governance_service),
    _: dict = Depends(get_current_user),
):
    return service.list_policies()


@router.put("/policies/parameters/{param_key}")
def update_system_parameter(
    param_key: str,
    payload: ParameterUpdateInput,
    service: GovernanceService = Depends(get_governance_service),
    _: dict = Depends(require_roles(*ADMIN_ONLY)),
):
    if param_key == "DEFAULT_CONTAINER_REPORT_THRESHOLD" and not (
        payload.param_value.is_integer() and 1 <= payload.param_value <= 50
    ):
        raise HTTPException(status_code=422, detail="El umbral debe ser un entero de 1 a 50")
    return service.update_parameter(param_key, payload)


@router.post("/policies/multipliers", status_code=status.HTTP_201_CREATED)
def upsert_material_multiplier(
    payload: MultiplierCreateInput,
    service: GovernanceService = Depends(get_governance_service),
    _: dict = Depends(require_roles(*ADMIN_ONLY)),
):
    return service.upsert_multiplier(payload)


@router.post(
    "/staff",
    response_model=StaffMemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_operational_staff(
    payload: StaffCreateInput,
    service: GovernanceService = Depends(get_governance_service),
    _: dict = Depends(require_roles(*ADMIN_ONLY)),
):
    try:
        return service.register_staff(payload)
    except InvalidStaffRoleError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except StaffEmailConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.get("/staff", response_model=List[StaffMemberResponse])
def list_staff(
    service: GovernanceService = Depends(get_governance_service),
    _: dict = Depends(require_roles(*ADMIN_ONLY)),
):
    return service.list_staff()


@router.delete("/staff/{user_id}")
def deactivate_staff_member(
    user_id: int,
    service: GovernanceService = Depends(get_governance_service),
    _: dict = Depends(require_roles(*ADMIN_ONLY)),
):
    try:
        return service.deactivate_staff(user_id)
    except StaffNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.patch("/staff/{user_id}/activate")
def activate_staff_member(
    user_id: int,
    service: GovernanceService = Depends(get_governance_service),
    _: dict = Depends(require_roles(*ADMIN_ONLY)),
):
    try:
        return service.activate_staff(user_id)
    except StaffNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

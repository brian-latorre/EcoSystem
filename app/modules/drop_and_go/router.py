from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.auth.dependencies import get_current_user, require_roles
from app.modules.auth.models import UserRole
from app.modules.drop_and_go.schemas import (
    CitizenNotificationResponse,
    DropAndGoBatchCreateInput,
    DropAndGoCreateInput,
    DropAndGoResponse,
)
from app.modules.drop_and_go.service import DropAndGoService
from app.modules.drop_and_go.observers import ContainerUnavailableError


router = APIRouter(
    prefix="/drop-and-go",
    tags=["Solicitudes Drop & Go (HU-003 / HU-011)"],
)

DRIVER_ROLES = (
    UserRole.CONDUCTOR,
    UserRole.ADMIN,
    UserRole.COORDINADOR,
    UserRole.SUPERVISOR,
)


def get_drop_and_go_service(db: Session = Depends(get_db)) -> DropAndGoService:
    return DropAndGoService(db)


def _enforce_citizen_ownership(current_user: dict, citizen_id: int) -> None:
    if (
        current_user.get("role") == UserRole.CIUDADANO.value
        and citizen_id != current_user["user_id"]
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El citizen_id no coincide con el usuario autenticado",
        )


@router.post(
    "/requests",
    response_model=DropAndGoResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_drop_and_go_request(
    payload: DropAndGoCreateInput,
    service: DropAndGoService = Depends(get_drop_and_go_service),
    current_user: dict = Depends(get_current_user),
):
    _enforce_citizen_ownership(current_user, payload.citizen_id)
    return service.create_request(payload)


@router.post(
    "/requests/batch",
    response_model=List[DropAndGoResponse],
    status_code=status.HTTP_201_CREATED,
)
def create_drop_and_go_batch_requests(
    payload: DropAndGoBatchCreateInput,
    service: DropAndGoService = Depends(get_drop_and_go_service),
    current_user: dict = Depends(get_current_user),
):
    _enforce_citizen_ownership(current_user, payload.citizen_id)
    return service.create_batch_requests(payload)


@router.get(
    "/requests/citizen/{citizen_id}",
    response_model=List[DropAndGoResponse],
)
def get_citizen_requests(
    citizen_id: int,
    service: DropAndGoService = Depends(get_drop_and_go_service),
    current_user: dict = Depends(get_current_user),
):
    _enforce_citizen_ownership(current_user, citizen_id)
    return service.get_citizen_requests(citizen_id)


@router.post("/containers/{container_code}/empty")
def mark_container_emptied(
    container_code: str,
    service: DropAndGoService = Depends(get_drop_and_go_service),
    _: dict = Depends(require_roles(*DRIVER_ROLES)),
):
    try:
        return service.mark_container_emptied(container_code)
    except ContainerUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/sectors/{zone_sector}/announce-arrival")
def announce_truck_arrival(
    zone_sector: str,
    service: DropAndGoService = Depends(get_drop_and_go_service),
    _: dict = Depends(require_roles(*DRIVER_ROLES)),
):
    return service.announce_truck_arrival(zone_sector)


@router.get(
    "/notifications/{citizen_id}",
    response_model=List[CitizenNotificationResponse],
)
def get_citizen_notifications(
    citizen_id: int,
    service: DropAndGoService = Depends(get_drop_and_go_service),
    current_user: dict = Depends(get_current_user),
):
    _enforce_citizen_ownership(current_user, citizen_id)
    return service.get_citizen_notifications(citizen_id)

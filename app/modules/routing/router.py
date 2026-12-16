from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.modules.auth.dependencies import require_roles
from app.modules.auth.models import UserRole
from app.modules.routing.repository import RoutingContainerRepository
from app.modules.routing.schemas import (
    RoadBlockageCreate,
    RoadBlockageResponse,
    RoutePlanResponse,
    RoutingModeEnum,
)
from app.modules.routing.service import RoutingService

router = APIRouter(
    prefix="/routes",
    tags=["Motor de Enrutamiento TSP (HU-009 / HU-010)"],
)

ROUTING_ROLES = (
    UserRole.CONDUCTOR,
    UserRole.ADMIN,
    UserRole.COORDINADOR,
    UserRole.SUPERVISOR,
)


def get_routing_service(db: Session = Depends(get_db)) -> RoutingService:
    return RoutingService(RoutingContainerRepository(db))


@router.get("/optimal-daily", response_model=RoutePlanResponse)
def get_daily_optimal_route(
    mode: RoutingModeEnum = Query(RoutingModeEnum.TWO_OPT),
    origin_lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    origin_lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    service: RoutingService = Depends(get_routing_service),
    _: dict = Depends(require_roles(*ROUTING_ROLES)),
):
    return service.compute_daily_route(mode, origin_lat=origin_lat, origin_lon=origin_lon)


@router.get("/blockages", response_model=List[RoadBlockageResponse])
def list_active_road_blockages(
    service: RoutingService = Depends(get_routing_service),
    _: dict = Depends(require_roles(*ROUTING_ROLES)),
):
    return service.list_active_blockages()


@router.post(
    "/blockages",
    response_model=RoadBlockageResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_road_blockage(
    payload: RoadBlockageCreate,
    service: RoutingService = Depends(get_routing_service),
    _: dict = Depends(require_roles(*ROUTING_ROLES)),
):
    return service.create_blockage(payload)


@router.delete("/blockages/{blockage_id}")
def delete_road_blockage(
    blockage_id: int,
    service: RoutingService = Depends(get_routing_service),
    _: dict = Depends(require_roles(*ROUTING_ROLES)),
):
    deactivated = service.deactivate_blockage(blockage_id)
    if deactivated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bloqueo vial no encontrado o ya desactivado",
        )
    return {"status": "deactivated", "id": blockage_id}

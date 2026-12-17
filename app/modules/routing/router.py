from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.modules.auth.dependencies import require_roles
from app.modules.auth.models import UserRole
from app.modules.routing.repository import RoutingContainerRepository
from app.modules.routing.schemas import (
    RouteMonitoringSummaryResponse,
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

MONITORING_ROLES = (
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


@router.get("/monitoring/summary", response_model=RouteMonitoringSummaryResponse)
def get_route_monitoring_summary(
    mode: RoutingModeEnum = Query(RoutingModeEnum.TWO_OPT),
    service: RoutingService = Depends(get_routing_service),
    _: dict = Depends(require_roles(*MONITORING_ROLES)),
):
    return service.get_monitoring_summary(mode)

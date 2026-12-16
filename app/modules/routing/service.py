from collections import OrderedDict
from typing import Any, Dict, List, Optional, Tuple
from app.core.config import get_settings
from app.modules.routing.adapters import OpenRouteServiceAdapter
from app.modules.routing.repository import RoutingContainerRepository
from app.modules.routing.schemas import RoutingModeEnum
from app.modules.routing.strategies import (
    GeoNode,
    IRoutingStrategy,
    NearestNeighborTSPStrategy,
    RoadNetworkAdapterTSPStrategy,
    RoutePlannerContext,
    TwoOptTSPStrategy,
)


FALLBACK_RIMAC_NODES: List[GeoNode] = [
    GeoNode(1, "CONT-RIMAC-01", -12.0365, -77.0241, "Alameda de los Descalzos cdra. 1"),
    GeoNode(2, "CONT-RIMAC-02", -12.0392, -77.0289, "Jr. Trujillo cdra. 4"),
    GeoNode(3, "CONT-RIMAC-03", -12.0271, -77.0315, "Av. Samuel Alcázar cdra. 6"),
    GeoNode(6, "CONT-RIMAC-06", -12.0322, -77.0381, "Av. Caquetá cdra. 2"),
]


_SHARED_ROAD_CACHE: "OrderedDict[Tuple[Any, ...], Tuple[float, Dict[str, Any]]]" = OrderedDict()


class RoutingService:
    def __init__(self, repository: RoutingContainerRepository):
        self._repository = repository
        self._settings = get_settings()

    @classmethod
    def clear_road_cache(cls) -> None:
        _SHARED_ROAD_CACHE.clear()

    def _build_road_adapter(self) -> OpenRouteServiceAdapter:
        return OpenRouteServiceAdapter(
            api_key=self._settings.OPENROUTESERVICE_API_KEY,
            osrm_base_url=self._settings.OSRM_BASE_URL,
            timeout_seconds=self._settings.ROUTING_HTTP_TIMEOUT_SECONDS,
            cache_ttl_seconds=300.0,
            cache_store=_SHARED_ROAD_CACHE,
        )

    def _resolve_strategy(self, mode: RoutingModeEnum) -> IRoutingStrategy:
        if mode == RoutingModeEnum.ROAD:
            return RoadNetworkAdapterTSPStrategy(self._build_road_adapter())
        if mode == RoutingModeEnum.TWO_OPT:
            return TwoOptTSPStrategy(self._build_road_adapter())
        return NearestNeighborTSPStrategy()

    def compute_daily_route(
        self,
        mode: RoutingModeEnum,
        origin_lat: Optional[float] = None,
        origin_lon: Optional[float] = None,
    ) -> Dict[str, Any]:
        depot = GeoNode(
            0,
            "DEPOT-RIMAC",
            self._settings.MUNICIPAL_DEPOT_LAT,
            self._settings.MUNICIPAL_DEPOT_LON,
            "Cochera Municipal del Rímac",
        )
        start_node = (
            GeoNode(
                -1,
                "TRUCK-CURRENT",
                origin_lat,
                origin_lon,
                "Ubicación actual del camión",
            )
            if origin_lat is not None and origin_lon is not None
            else depot
        )
        stops = self._repository.get_full_stops_or_fallback(FALLBACK_RIMAC_NODES)
        strategy = self._resolve_strategy(mode)
        return RoutePlannerContext(strategy).compute_optimal_circuit(
            start_node, stops, return_depot=depot
        )

    def get_monitoring_summary(
        self, mode: RoutingModeEnum = RoutingModeEnum.TWO_OPT
    ) -> Dict[str, Any]:
        route_plan = self.compute_daily_route(mode)
        containers_status = self._repository.get_container_status_counts()
        return {
            "ordered_stops": route_plan.get("ordered_stops", []),
            "total_stops": route_plan.get("total_stops", 0),
            "total_distance_km": route_plan.get("total_distance_km", 0.0),
            "estimated_total_minutes": route_plan.get("estimated_total_minutes", 0.0),
            "route_geometry": route_plan.get("route_geometry", []),
            "return_geometry": route_plan.get("return_geometry", []),
            "containers_status": containers_status,
        }

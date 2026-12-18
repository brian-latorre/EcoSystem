from abc import ABC, abstractmethod
from dataclasses import dataclass, asdict, field
import math
from typing import List, Dict, Any, Callable, Optional, Tuple
from app.modules.routing.adapters import IExternalDistancePort


@dataclass(frozen=True)
class GeoNode:
    container_id: int
    code: str
    latitude: float
    longitude: float
    address: str

    def __post_init__(self):
        if not (-90.0 <= self.latitude <= 90.0):
            raise ValueError(f"Latitud inválida: {self.latitude}")
        if not (-180.0 <= self.longitude <= 180.0):
            raise ValueError(f"Longitud inválida: {self.longitude}")


@dataclass(frozen=True)
class RouteStop:
    sequence_order: int
    container_id: int
    container_code: str
    address: str
    latitude: float
    longitude: float
    leg_distance_km: float
    estimated_arrival_min: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RoutePlan:
    algorithm: str
    total_stops: int
    total_distance_km: float
    estimated_total_minutes: float
    ordered_stops: List[RouteStop]
    route_geometry: List[List[float]] = field(default_factory=list)
    return_geometry: List[List[float]] = field(default_factory=list)
    routing_source: str = "haversine_geodesic"
    savings_vs_baseline_km: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "algorithm": self.algorithm,
            "total_stops": self.total_stops,
            "total_distance_km": self.total_distance_km,
            "estimated_total_minutes": self.estimated_total_minutes,
            "ordered_stops": [s.to_dict() for s in self.ordered_stops],
            "route_geometry": self.route_geometry,
            "return_geometry": self.return_geometry,
            "routing_source": self.routing_source,
            "savings_vs_baseline_km": self.savings_vs_baseline_km,
        }


class IRoutingStrategy(ABC):
    @abstractmethod
    def calculate_route(
        self, depot: GeoNode, stops: List[GeoNode], return_depot: Optional[GeoNode] = None
    ) -> RoutePlan:
        pass


def _merge_geometry(target: List[List[float]], leg_points: List[List[float]]) -> None:
    for pt in leg_points:
        if not target or (abs(target[-1][0] - pt[0]) > 1e-7 or abs(target[-1][1] - pt[1]) > 1e-7):
            target.append([pt[0], pt[1]])


def _resolve_routing_source(sources: List[str]) -> str:
    if not sources:
        return "haversine_geodesic"
    if "ors_street_network" in sources:
        return "ors_street_network"
    if "osrm_street_network" in sources:
        return "osrm_street_network"
    return sources[0]


def _is_same_location(a: GeoNode, b: GeoNode) -> bool:
    return abs(a.latitude - b.latitude) <= 1e-6 and abs(a.longitude - b.longitude) <= 1e-6


def _build_route_plan(
    depot: GeoNode,
    ordered_nodes: List[GeoNode],
    distance_metric: Callable[[GeoNode, GeoNode], float],
    algorithm: str,
    speed: float,
    savings_vs_baseline_km: float = 0.0,
    return_depot: Optional[GeoNode] = None,
) -> RoutePlan:
    end_depot = return_depot or depot
    if not ordered_nodes:
        if not _is_same_location(depot, end_depot):
            return_km = distance_metric(depot, end_depot)
            return RoutePlan(
                algorithm=algorithm,
                total_stops=0,
                total_distance_km=round(return_km, 2),
                estimated_total_minutes=round((return_km / speed) * 60, 1),
                ordered_stops=[],
                route_geometry=[],
                return_geometry=[
                    [depot.latitude, depot.longitude],
                    [end_depot.latitude, end_depot.longitude],
                ],
                routing_source="haversine_geodesic",
                savings_vs_baseline_km=0.0,
            )
        return RoutePlan(
            algorithm=algorithm,
            total_stops=0,
            total_distance_km=0.0,
            estimated_total_minutes=0.0,
            ordered_stops=[],
            route_geometry=[],
            return_geometry=[],
            routing_source="haversine_geodesic",
            savings_vs_baseline_km=0.0,
        )

    ordered_stops: List[RouteStop] = []
    route_geometry: List[List[float]] = [[depot.latitude, depot.longitude]]
    current = depot
    total_km = 0.0

    for step, node in enumerate(ordered_nodes, start=1):
        leg_km = distance_metric(current, node)
        total_km += leg_km
        route_geometry.append([node.latitude, node.longitude])
        ordered_stops.append(
            RouteStop(
                step,
                node.container_id,
                node.code,
                node.address,
                node.latitude,
                node.longitude,
                round(leg_km, 2),
                round((total_km / speed) * 60, 1),
            )
        )
        current = node

    end_depot = return_depot or depot
    return_geometry = [
        [ordered_nodes[-1].latitude, ordered_nodes[-1].longitude],
        [end_depot.latitude, end_depot.longitude],
    ]

    return RoutePlan(
        algorithm=algorithm,
        total_stops=len(ordered_stops),
        total_distance_km=round(total_km, 2),
        estimated_total_minutes=round((total_km / speed) * 60, 1),
        ordered_stops=ordered_stops,
        route_geometry=route_geometry,
        return_geometry=return_geometry,
        routing_source="haversine_geodesic",
        savings_vs_baseline_km=round(max(0.0, savings_vs_baseline_km), 2),
    )


def _build_road_route_plan(
    depot: GeoNode,
    ordered_nodes: List[GeoNode],
    leg_lookup: Callable[[GeoNode, GeoNode], Dict[str, Any]],
    algorithm: str,
    savings_vs_baseline_km: float = 0.0,
    return_depot: Optional[GeoNode] = None,
) -> RoutePlan:
    end_depot = return_depot or depot
    if not ordered_nodes:
        if not _is_same_location(depot, end_depot):
            return_leg = leg_lookup(depot, end_depot)
            return_km = float(return_leg["distance_km"])
            return_min = float(return_leg["duration_min"])
            return_geometry = return_leg.get("geometry") or [
                [depot.latitude, depot.longitude],
                [end_depot.latitude, end_depot.longitude],
            ]
            return RoutePlan(
                algorithm=algorithm,
                total_stops=0,
                total_distance_km=round(return_km, 2),
                estimated_total_minutes=round(return_min, 1),
                ordered_stops=[],
                route_geometry=[],
                return_geometry=return_geometry,
                routing_source=_resolve_routing_source(
                    [str(return_leg.get("source", "fallback_estimated"))]
                ),
                savings_vs_baseline_km=0.0,
            )
        return RoutePlan(
            algorithm=algorithm,
            total_stops=0,
            total_distance_km=0.0,
            estimated_total_minutes=0.0,
            ordered_stops=[],
            route_geometry=[],
            return_geometry=[],
            routing_source="osrm_street_network",
            savings_vs_baseline_km=0.0,
        )

    ordered_stops: List[RouteStop] = []
    route_geometry: List[List[float]] = []
    sources: List[str] = []
    current = depot
    total_km = 0.0
    total_min = 0.0

    for step, node in enumerate(ordered_nodes, start=1):
        leg = leg_lookup(current, node)
        leg_km = float(leg["distance_km"])
        leg_min = float(leg["duration_min"])
        total_km += leg_km
        total_min += leg_min
        sources.append(str(leg.get("source", "fallback_estimated")))
        _merge_geometry(
            route_geometry,
            leg.get("geometry") or [[current.latitude, current.longitude], [node.latitude, node.longitude]],
        )

        ordered_stops.append(
            RouteStop(
                step,
                node.container_id,
                node.code,
                node.address,
                node.latitude,
                node.longitude,
                round(leg_km, 2),
                round(total_min, 1),
            )
        )
        current = node

    end_depot = return_depot or depot
    return_leg = leg_lookup(ordered_nodes[-1], end_depot)
    sources.append(str(return_leg.get("source", "fallback_estimated")))
    return_geometry = return_leg.get("geometry") or [
        [ordered_nodes[-1].latitude, ordered_nodes[-1].longitude],
        [end_depot.latitude, end_depot.longitude],
    ]

    return RoutePlan(
        algorithm=algorithm,
        total_stops=len(ordered_stops),
        total_distance_km=round(total_km, 2),
        estimated_total_minutes=round(total_min, 1),
        ordered_stops=ordered_stops,
        route_geometry=route_geometry,
        return_geometry=return_geometry,
        routing_source=_resolve_routing_source(sources),
        savings_vs_baseline_km=round(max(0.0, savings_vs_baseline_km), 2),
    )


def _nearest_neighbor_order(
    depot: GeoNode,
    stops: List[GeoNode],
    distance_metric: Callable[[GeoNode, GeoNode], float],
) -> List[GeoNode]:
    unvisited = list(stops)
    ordered: List[GeoNode] = []
    current = depot

    while unvisited:
        nearest = min(unvisited, key=lambda node: distance_metric(current, node))
        ordered.append(nearest)
        current = nearest
        unvisited.remove(nearest)

    return ordered


def _solve_circuit(
    depot: GeoNode,
    stops: List[GeoNode],
    distance_metric: Callable[[GeoNode, GeoNode], float],
    algorithm: str,
    speed: float,
    return_depot: Optional[GeoNode] = None,
) -> RoutePlan:
    ordered_nodes = _nearest_neighbor_order(depot, stops, distance_metric)
    return _build_route_plan(
        depot, ordered_nodes, distance_metric, algorithm, speed, return_depot=return_depot
    )


class NearestNeighborTSPStrategy(IRoutingStrategy):
    speed_kmh: float = 22.0

    @staticmethod
    def _distance(p1: GeoNode, p2: GeoNode) -> float:
        d_lat = math.radians(p2.latitude - p1.latitude)
        d_lon = math.radians(p2.longitude - p1.longitude)
        a = (
            math.sin(d_lat / 2) ** 2
            + math.cos(math.radians(p1.latitude))
            * math.cos(math.radians(p2.latitude))
            * math.sin(d_lon / 2) ** 2
        )
        return round(2 * 6371.0 * math.asin(math.sqrt(a)), 3)

    def calculate_route(
        self, depot: GeoNode, stops: List[GeoNode], return_depot: Optional[GeoNode] = None
    ) -> RoutePlan:
        return _solve_circuit(
            depot,
            stops,
            self._distance,
            "NearestNeighborTSPStrategy",
            self.speed_kmh,
            return_depot=return_depot,
        )


class RoadNetworkAdapterTSPStrategy(IRoutingStrategy):
    speed_kmh: float = 20.0

    def __init__(self, adapter: IExternalDistancePort):
        self._adapter = adapter

    def _get_leg(self, p1: GeoNode, p2: GeoNode) -> Dict[str, Any]:
        return self._adapter.get_road_leg(
            (p1.latitude, p1.longitude),
            (p2.latitude, p2.longitude),
        )

    def calculate_route(
        self, depot: GeoNode, stops: List[GeoNode], return_depot: Optional[GeoNode] = None
    ) -> RoutePlan:
        if not stops:
            return _build_road_route_plan(
                depot,
                [],
                self._get_leg,
                "RoadNetworkAdapterTSPStrategy",
                return_depot=return_depot,
            )

        leg_cache: Dict[Tuple[int, int], Dict[str, Any]] = {}

        def cached_leg(p1: GeoNode, p2: GeoNode) -> Dict[str, Any]:
            key = (p1.container_id, p2.container_id)
            if key not in leg_cache:
                leg_cache[key] = self._get_leg(p1, p2)
            return leg_cache[key]

        def road_distance(p1: GeoNode, p2: GeoNode) -> float:
            return float(cached_leg(p1, p2)["distance_km"])

        ordered_nodes = _nearest_neighbor_order(depot, stops, road_distance)
        return _build_road_route_plan(
            depot,
            ordered_nodes,
            cached_leg,
            "RoadNetworkAdapterTSPStrategy",
            return_depot=return_depot,
        )


class TwoOptTSPStrategy(IRoutingStrategy):
    speed_kmh: float = 22.0

    def __init__(self, adapter: Optional[IExternalDistancePort] = None):
        self._adapter = adapter

    @staticmethod
    def _path_distance(
        depot: GeoNode,
        route: List[GeoNode],
        metric: Callable[[GeoNode, GeoNode], float],
    ) -> float:
        if not route:
            return 0.0
        total = metric(depot, route[0])
        for idx in range(len(route) - 1):
            total += metric(route[idx], route[idx + 1])
        return total

    def _optimize_order(
        self,
        depot: GeoNode,
        stops: List[GeoNode],
        metric: Callable[[GeoNode, GeoNode], float],
    ) -> Tuple[List[GeoNode], float]:
        baseline = _nearest_neighbor_order(depot, stops, metric)
        baseline_dist = self._path_distance(depot, baseline, metric)
        if len(baseline) < 3:
            return baseline, 0.0

        best = list(baseline)
        best_dist = baseline_dist
        improved = True
        while improved:
            improved = False
            for i in range(len(best) - 1):
                for j in range(i + 1, len(best)):
                    candidate = best[:i] + best[i : j + 1][::-1] + best[j + 1 :]
                    cand_dist = self._path_distance(depot, candidate, metric)
                    if cand_dist + 1e-6 < best_dist:
                        best = candidate
                        best_dist = cand_dist
                        improved = True

        savings = max(0.0, baseline_dist - best_dist)
        return best, savings

    def calculate_route(
        self, depot: GeoNode, stops: List[GeoNode], return_depot: Optional[GeoNode] = None
    ) -> RoutePlan:
        if self._adapter is None:
            metric = NearestNeighborTSPStrategy._distance
            best, savings = self._optimize_order(depot, stops, metric)
            return _build_route_plan(
                depot,
                best,
                metric,
                "TwoOptTSPStrategy",
                self.speed_kmh,
                savings_vs_baseline_km=savings,
                return_depot=return_depot,
            )

        if not stops:
            return _build_road_route_plan(
                depot,
                [],
                lambda p1, p2: self._adapter.get_road_leg(
                    (p1.latitude, p1.longitude),
                    (p2.latitude, p2.longitude),
                ),
                "TwoOptTSPStrategy",
                return_depot=return_depot,
            )

        leg_cache: Dict[Tuple[int, int], Dict[str, Any]] = {}

        def cached_leg(p1: GeoNode, p2: GeoNode) -> Dict[str, Any]:
            key = (p1.container_id, p2.container_id)
            if key not in leg_cache:
                leg_cache[key] = self._adapter.get_road_leg(
                    (p1.latitude, p1.longitude),
                    (p2.latitude, p2.longitude),
                )
            return leg_cache[key]

        def road_distance(p1: GeoNode, p2: GeoNode) -> float:
            return float(cached_leg(p1, p2)["distance_km"])

        best, savings = self._optimize_order(depot, stops, road_distance)
        return _build_road_route_plan(
            depot,
            best,
            cached_leg,
            "TwoOptTSPStrategy",
            savings_vs_baseline_km=savings,
            return_depot=return_depot,
        )


class RoutePlannerContext:
    def __init__(self, strategy: IRoutingStrategy):
        self._strategy = strategy

    def set_strategy(self, strategy: IRoutingStrategy) -> None:
        self._strategy = strategy

    def compute_optimal_circuit(
        self,
        depot: GeoNode,
        containers: List[GeoNode],
        return_depot: Optional[GeoNode] = None,
    ) -> Dict[str, Any]:
        return self._strategy.calculate_route(
            depot, containers, return_depot=return_depot
        ).to_dict()

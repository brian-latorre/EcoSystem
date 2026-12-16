from typing import Any, Dict, List, Tuple
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.modules.auth.security import create_access_token
from app.modules.routing.adapters import (
    IExternalDistancePort,
    OSRMRoadRoutingClient,
    OpenRouteServiceAdapter,
    _haversine_km,
)
from app.modules.routing.models import RoadBlockage
from app.modules.routing.router import router as routing_router
from app.modules.routing.schemas import RoutingModeEnum
from app.modules.routing.service import RoutingService
from app.modules.routing.strategies import (
    GeoNode,
    NearestNeighborTSPStrategy,
    RoadNetworkAdapterTSPStrategy,
    RoutePlannerContext,
    TwoOptTSPStrategy,
)


class _FakeHTTPResponse:
    def __init__(self, payload: Dict[str, Any], status_code: int = 200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("HTTP error", request=None, response=None)

    def json(self) -> Dict[str, Any]:
        return self._payload


def _build_osrm_payload(routes: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {"code": "Ok", "routes": routes}


def _make_routing_test_app():
    RoutingService.clear_road_cache()
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    RoadBlockage.__table__.create(bind=engine)

    test_app = FastAPI()
    test_app.include_router(routing_router, prefix="/api/v1")

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    test_app.dependency_overrides[get_db] = override_get_db
    return TestClient(test_app), engine


def test_geonode_value_object_immutability_and_validation():
    node = GeoNode(1, "CONT-01", -12.0365, -77.0241, "Jr. Trujillo")
    assert node.container_id == 1
    assert node.code == "CONT-01"

    with pytest.raises(Exception):
        node.latitude = -12.0000

    with pytest.raises(ValueError, match="Latitud inválida"):
        GeoNode(2, "CONT-ERR", 95.0, -77.0, "Punto Inválido")

    with pytest.raises(ValueError, match="Longitud inválida"):
        GeoNode(3, "CONT-ERR", -12.0, 190.0, "Punto Inválido")


def test_nearest_neighbor_tsp_strategy_computation():
    depot = GeoNode(0, "DEPOT-RIMAC", -12.0298, -77.0285, "Cochera Municipal")
    nodes = [
        GeoNode(1, "CONT-01", -12.0365, -77.0241, "Alameda"),
        GeoNode(2, "CONT-02", -12.0392, -77.0289, "Jr. Trujillo"),
        GeoNode(3, "CONT-03", -12.0271, -77.0315, "Av. Alcázar"),
    ]
    strategy = NearestNeighborTSPStrategy()
    result = strategy.calculate_route(depot, nodes)

    assert result.algorithm == "NearestNeighborTSPStrategy"
    assert result.total_stops == 3
    assert result.total_distance_km > 0.0
    assert result.routing_source == "haversine_geodesic"
    assert len(result.route_geometry) == 4
    assert len(result.ordered_stops) == 3
    assert [s.sequence_order for s in result.ordered_stops] == [1, 2, 3]


def test_strategy_edge_case_empty_nodes():
    depot = GeoNode(0, "DEPOT-RIMAC", -12.0298, -77.0285, "Cochera Municipal")
    strategy = NearestNeighborTSPStrategy()
    result = strategy.calculate_route(depot, [])
    assert result.total_stops == 0
    assert result.total_distance_km == 0.0
    assert result.ordered_stops == []
    assert result.route_geometry == []


def test_osrm_client_and_adapter_convert_geojson_lon_lat_to_lat_lon_and_cache(monkeypatch):
    calls = {"count": 0}

    def fake_get(self, url, params=None, **kwargs):
        calls["count"] += 1
        assert "/route/v1/driving/" in url
        assert params["geometries"] == "geojson"
        assert params["overview"] == "full"
        return _FakeHTTPResponse(
            _build_osrm_payload(
                [
                    {
                        "distance": 1450.0,
                        "duration": 240.0,
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [
                                [-77.0285, -12.0298],
                                [-77.0270, -12.0320],
                                [-77.0255, -12.0345],
                                [-77.0241, -12.0365],
                            ],
                        },
                    }
                ]
            )
        )

    monkeypatch.setattr(httpx.Client, "get", fake_get)

    osrm_client = OSRMRoadRoutingClient(base_url="https://mock.osrm.local")
    adapter = OpenRouteServiceAdapter(osrm_client=osrm_client)
    assert isinstance(adapter, IExternalDistancePort)

    leg_1 = adapter.get_road_leg((-12.0298, -77.0285), (-12.0365, -77.0241))
    leg_2 = adapter.get_road_leg((-12.0298, -77.0285), (-12.0365, -77.0241))

    assert calls["count"] == 1
    assert leg_1["source"] == "osrm_street_network"
    assert leg_1["distance_km"] == 1.45
    assert leg_1["duration_min"] == 4.0
    assert leg_1["detour_applied"] is False
    assert len(leg_1["geometry"]) == 4
    assert leg_1["geometry"][0] == [-12.0298, -77.0285]
    assert leg_1["geometry"][-1] == [-12.0365, -77.0241]
    assert leg_2 == leg_1


def test_route_planner_context_and_differentiated_haversine_vs_road(monkeypatch):
    def fake_get(self, url, params=None, **kwargs):
        coords_part = url.split("/driving/")[1]
        pts = [tuple(map(float, pair.split(","))) for pair in coords_part.split(";")]
        (lon1, lat1), (lon2, lat2) = pts[0], pts[-1]
        mid_lon = (lon1 + lon2) / 2.0 + 0.0012
        mid_lat = (lat1 + lat2) / 2.0 - 0.0009
        return _FakeHTTPResponse(
            _build_osrm_payload(
                [
                    {
                        "distance": 1820.0,
                        "duration": 330.0,
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [
                                [lon1, lat1],
                                [mid_lon, mid_lat],
                                [lon2, lat2],
                            ],
                        },
                    }
                ]
            )
        )

    monkeypatch.setattr(httpx.Client, "get", fake_get)

    depot = GeoNode(0, "DEPOT-RIMAC", -12.0298, -77.0285, "Cochera Municipal")
    nodes = [
        GeoNode(1, "CONT-01", -12.0365, -77.0241, "Alameda"),
        GeoNode(2, "CONT-02", -12.0392, -77.0289, "Jr. Trujillo"),
    ]

    context = RoutePlannerContext(NearestNeighborTSPStrategy())
    plan_haversine = context.compute_optimal_circuit(depot, nodes)

    adapter = OpenRouteServiceAdapter()
    context.set_strategy(RoadNetworkAdapterTSPStrategy(adapter))
    plan_road = context.compute_optimal_circuit(depot, nodes)

    assert plan_haversine["algorithm"] == "NearestNeighborTSPStrategy"
    assert plan_road["algorithm"] == "RoadNetworkAdapterTSPStrategy"
    assert plan_haversine["routing_source"] == "haversine_geodesic"
    assert plan_road["routing_source"] == "osrm_street_network"
    assert len(plan_road["route_geometry"]) > len(plan_haversine["route_geometry"])
    assert plan_road["total_distance_km"] != plan_haversine["total_distance_km"]


def test_two_opt_tsp_strategy_improves_crossing_route_over_road_adapter():
    depot = GeoNode(0, "DEPOT-RIMAC", -12.0298, -77.0285, "Cochera Municipal")
    nodes = [
        GeoNode(1, "CONT-01", -12.0300, -77.0250, "Punto A"),
        GeoNode(2, "CONT-02", -12.0350, -77.0250, "Punto B"),
        GeoNode(3, "CONT-03", -12.0350, -77.0320, "Punto C"),
        GeoNode(4, "CONT-04", -12.0300, -77.0320, "Punto D"),
    ]

    # Matriz diseñada para que Nearest Neighbor tome 0->1->3->2->4 (1.0+1.1+1.1+8.0 = 11.2 km)
    # mientras 2-Opt invierte el segmento [3,2] a 0->1->2->3->4 (1.0+1.2+1.1+1.3 = 4.6 km).
    coord_to_id: Dict[Tuple[float, float], int] = {
        (n.latitude, n.longitude): n.container_id for n in [depot, *nodes]
    }
    matrix = {
        (0, 1): 1.0, (0, 2): 4.0, (0, 3): 5.0, (0, 4): 6.0,
        (1, 2): 1.2, (1, 3): 1.1, (1, 4): 6.0,
        (2, 1): 1.2, (2, 3): 1.1, (2, 4): 8.0,
        (3, 1): 1.1, (3, 2): 1.1, (3, 4): 1.3,
        (4, 1): 6.0, (4, 2): 8.0, (4, 3): 1.3,
    }

    class FakeRoadAdapter(IExternalDistancePort):
        def get_driving_distance_km(self, origin, destination):
            return self.get_road_leg(origin, destination)["distance_km"]

        def get_road_leg(self, origin, destination, avoid_zones=None):
            a = coord_to_id[origin]
            b = coord_to_id[destination]
            dist = matrix.get((a, b), 3.0)
            mid = [(origin[0] + destination[0]) / 2, (origin[1] + destination[1]) / 2]
            return {
                "distance_km": dist,
                "duration_min": round(dist * 3.0, 1),
                "geometry": [[origin[0], origin[1]], mid, [destination[0], destination[1]]],
                "source": "osrm_street_network",
                "detour_applied": False,
                "avoided_blockages": [],
            }

    adapter = FakeRoadAdapter()
    road_nn = RoadNetworkAdapterTSPStrategy(adapter).calculate_route(depot, nodes)
    two_opt = TwoOptTSPStrategy(adapter).calculate_route(depot, nodes)

    assert two_opt.algorithm == "TwoOptTSPStrategy"
    assert two_opt.total_stops == 4
    assert two_opt.total_distance_km < road_nn.total_distance_km
    assert two_opt.savings_vs_baseline_km > 0.0
    assert two_opt.routing_source == "osrm_street_network"
    assert len(two_opt.route_geometry) > 5


def test_two_opt_tsp_strategy_geodesic_default_without_adapter():
    depot = GeoNode(0, "DEPOT-RIMAC", -12.0298, -77.0285, "Cochera Municipal")
    nodes = [
        GeoNode(1, "CONT-01", -12.0365, -77.0241, "Alameda"),
        GeoNode(2, "CONT-02", -12.0392, -77.0289, "Jr. Trujillo"),
        GeoNode(3, "CONT-03", -12.0271, -77.0315, "Av. Alcázar"),
        GeoNode(4, "CONT-04", -12.0322, -77.0381, "Av. Caquetá"),
    ]
    nn_plan = NearestNeighborTSPStrategy().calculate_route(depot, nodes)
    opt_plan = TwoOptTSPStrategy().calculate_route(depot, nodes)

    assert opt_plan.algorithm == "TwoOptTSPStrategy"
    assert opt_plan.total_stops == 4
    assert opt_plan.total_distance_km <= nn_plan.total_distance_km
    assert [s.sequence_order for s in opt_plan.ordered_stops] == [1, 2, 3, 4]


def _driver_headers() -> Dict[str, str]:
    token = create_access_token(2, "CONDUCTOR", "conductor@rimac.gob.pe")
    return {"Authorization": f"Bearer {token}"}


def test_blockage_crud_triggers_automatic_detour_and_cleans_up(monkeypatch):
    client, _ = _make_routing_test_app()
    headers = _driver_headers()

    # Punto medio del tramo DEPOT (-12.0298, -77.0285) -> CONT-RIMAC-03 (-12.0271, -77.0315)
    blockage_lat = -12.02845
    blockage_lon = -77.03000

    orig_get = httpx.Client.get

    def fake_osrm_get(self, url, params=None, **kwargs):
        if "/route/v1/driving/" not in str(url):
            return orig_get(self, url, params=params, **kwargs)
        coords_part = str(url).split("/driving/")[1]
        pts = [tuple(map(float, pair.split(","))) for pair in coords_part.split(";")]
        if len(pts) == 3:
            dist_m = (
                _haversine_km(pts[0][1], pts[0][0], pts[1][1], pts[1][0])
                + _haversine_km(pts[1][1], pts[1][0], pts[2][1], pts[2][0])
            ) * 1000.0
            return _FakeHTTPResponse(
                _build_osrm_payload(
                    [
                        {
                            "distance": round(dist_m, 1),
                            "duration": round(dist_m / 6.0, 1),
                            "geometry": {
                                "type": "LineString",
                                "coordinates": [
                                    [pts[0][0], pts[0][1]],
                                    [pts[1][0], pts[1][1]],
                                    [pts[2][0], pts[2][1]],
                                ],
                            },
                        }
                    ]
                )
            )
        (lon1, lat1), (lon2, lat2) = pts[0], pts[1]
        dist_m = _haversine_km(lat1, lon1, lat2, lon2) * 1000.0 * 1.15
        mid_lon = (lon1 + lon2) / 2.0
        mid_lat = (lat1 + lat2) / 2.0
        return _FakeHTTPResponse(
            _build_osrm_payload(
                [
                    {
                        "distance": round(dist_m, 1),
                        "duration": round(dist_m / 6.0, 1),
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [
                                [lon1, lat1],
                                [mid_lon, mid_lat],
                                [lon2, lat2],
                            ],
                        },
                    }
                ]
            )
        )

    monkeypatch.setattr(httpx.Client, "get", fake_osrm_get)

    create_res = client.post(
        "/api/v1/routes/blockages",
        headers=headers,
        json={
            "label": "Obra en Av. Alcázar cdra. 4",
            "latitude": blockage_lat,
            "longitude": blockage_lon,
            "radius_m": 100.0,
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    blockage_id = created["id"]
    assert created["is_active"] is True

    list_res = client.get("/api/v1/routes/blockages", headers=headers)
    assert list_res.status_code == 200
    assert len(list_res.json()) == 1

    route_with_blockage = client.get("/api/v1/routes/optimal-daily?mode=road", headers=headers)
    assert route_with_blockage.status_code == 200
    plan_detour = route_with_blockage.json()
    assert plan_detour["active_blockages_count"] == 1
    assert "Obra en Av. Alcázar cdra. 4" in plan_detour["avoided_blockages"]
    assert plan_detour["routing_source"] == "osrm_street_network"

    del_res = client.delete(f"/api/v1/routes/blockages/{blockage_id}", headers=headers)
    assert del_res.status_code == 200
    assert del_res.json()["status"] == "deactivated"

    route_after_delete = client.get("/api/v1/routes/optimal-daily?mode=road", headers=headers)
    assert route_after_delete.status_code == 200
    plan_clean = route_after_delete.json()
    assert plan_clean["active_blockages_count"] == 0
    assert plan_clean["avoided_blockages"] == []


def test_osrm_timeout_falls_back_gracefully_with_http_200(monkeypatch):
    client, _ = _make_routing_test_app()
    headers = _driver_headers()

    orig_get = httpx.Client.get

    def fake_timeout(self, url, params=None, **kwargs):
        if "/route/v1/driving/" not in str(url):
            return orig_get(self, url, params=params, **kwargs)
        raise httpx.TimeoutException("OSRM timeout simulado")

    monkeypatch.setattr(httpx.Client, "get", fake_timeout)

    res = client.get("/api/v1/routes/optimal-daily?mode=road", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["routing_source"] == "fallback_estimated"
    assert body["total_stops"] > 0
    assert len(body["route_geometry"]) >= 2


def test_routing_service_returns_empty_stops_when_seeded_containers_are_available():
    class EmptySeededRepo:
        def get_full_stops_or_fallback(self, fallback_nodes):
            return []

    plan = RoutingService(EmptySeededRepo()).compute_daily_route(RoutingModeEnum.TWO_OPT)
    assert plan["algorithm"] == "TwoOptTSPStrategy"
    assert plan["total_stops"] == 0
    assert plan["ordered_stops"] == []


def test_optimal_daily_defaults_to_two_opt_and_supports_dynamic_origin_with_depot_return(monkeypatch):
    client, _ = _make_routing_test_app()
    headers = _driver_headers()

    orig_get = httpx.Client.get

    def fake_osrm_get(self, url, params=None, **kwargs):
        if "/route/v1/driving/" not in str(url):
            return orig_get(self, url, params=params, **kwargs)
        coords_part = str(url).split("/driving/")[1]
        pts = [tuple(map(float, pair.split(","))) for pair in coords_part.split(";")]
        (lon1, lat1), (lon2, lat2) = pts[0], pts[-1]
        dist_m = max(50.0, _haversine_km(lat1, lon1, lat2, lon2) * 1000.0 * 1.2)
        return _FakeHTTPResponse(
            _build_osrm_payload(
                [
                    {
                        "distance": round(dist_m, 1),
                        "duration": round(dist_m / 6.0, 1),
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [[lon1, lat1], [lon2, lat2]],
                        },
                    }
                ]
            )
        )

    monkeypatch.setattr(httpx.Client, "get", fake_osrm_get)

    default_res = client.get("/api/v1/routes/optimal-daily", headers=headers)
    assert default_res.status_code == 200
    default_body = default_res.json()
    assert default_body["algorithm"] == "TwoOptTSPStrategy"
    assert default_body["total_stops"] > 0
    assert default_body["savings_vs_baseline_km"] >= 0.0
    assert default_body["route_geometry"][0] == pytest.approx([-12.0298, -77.0285], abs=1e-4)
    assert default_body["return_geometry"][-1] == pytest.approx([-12.0298, -77.0285], abs=1e-4)

    origin_lat = -12.0392
    origin_lon = -77.0289
    dynamic_res = client.get(
        f"/api/v1/routes/optimal-daily?origin_lat={origin_lat}&origin_lon={origin_lon}",
        headers=headers,
    )
    assert dynamic_res.status_code == 200
    dynamic_body = dynamic_res.json()
    assert dynamic_body["algorithm"] == "TwoOptTSPStrategy"
    assert dynamic_body["savings_vs_baseline_km"] >= 0.0
    assert dynamic_body["route_geometry"][0] == pytest.approx([origin_lat, origin_lon], abs=1e-4)
    assert dynamic_body["return_geometry"][-1] == pytest.approx([-12.0298, -77.0285], abs=1e-4)


def test_adapter_cache_rounding_blockage_fingerprint_and_ttl_expiration(monkeypatch):
    calls = {"count": 0}
    now = {"t": 100.0}

    def fake_get(self, url, params=None, **kwargs):
        calls["count"] += 1
        return _FakeHTTPResponse(
            _build_osrm_payload(
                [
                    {
                        "distance": 900.0,
                        "duration": 150.0,
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [[-77.0285, -12.0298], [-77.0241, -12.0365]],
                        },
                    }
                ]
            )
        )

    monkeypatch.setattr(httpx.Client, "get", fake_get)
    monkeypatch.setattr("app.modules.routing.adapters.time.monotonic", lambda: now["t"])

    adapter = OpenRouteServiceAdapter(
        osrm_client=OSRMRoadRoutingClient(base_url="https://mock.osrm.local"),
        cache_ttl_seconds=300.0,
    )

    adapter.get_road_leg((-12.029801, -77.028501), (-12.036501, -77.024101))
    adapter.get_road_leg((-12.029804, -77.028504), (-12.036504, -77.024104))
    assert calls["count"] == 1

    adapter.get_road_leg(
        (-12.029801, -77.028501),
        (-12.036501, -77.024101),
        avoid_zones=[{"label": "Cierre", "latitude": -12.031, "longitude": -77.026, "radius_m": 60}],
    )
    assert calls["count"] == 2

    now["t"] += 301.0
    adapter.get_road_leg((-12.029801, -77.028501), (-12.036501, -77.024101))
    assert calls["count"] == 3

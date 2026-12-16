from abc import ABC, abstractmethod
from collections import OrderedDict
import hashlib
import json
import math
import time
from typing import Any, Dict, List, Optional, Tuple
import httpx


DEFAULT_DEMO_ORS_KEY = "demo_key_protected_by_adapter"
DEFAULT_OSRM_BASE_URL = "https://router.project-osrm.org"
ORS_DIRECTIONS_URL = "https://api.openrouteservice.org/v2/directions/driving-car/geojson"
METERS_PER_DEG_LAT = 111_320.0


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(d_lon / 2) ** 2
    )
    return 2.0 * 6371.0 * math.asin(math.sqrt(min(1.0, a)))


def _geojson_to_lat_lon(coords: List[List[float]]) -> List[List[float]]:
    return [[float(pt[1]), float(pt[0])] for pt in coords if len(pt) >= 2]


def _has_real_api_key(api_key: Optional[str]) -> bool:
    if not api_key:
        return False
    cleaned = api_key.strip()
    return bool(cleaned) and cleaned != DEFAULT_DEMO_ORS_KEY


def _avoid_zones_fingerprint(avoid_zones: Optional[List[Dict[str, Any]]]) -> str:
    if not avoid_zones:
        return "none"
    normalized = sorted(
        (
            round(float(z["latitude"]), 5),
            round(float(z["longitude"]), 5),
            round(float(z.get("radius_m", 80.0)), 1),
            str(z.get("label", "")),
        )
        for z in avoid_zones
    )
    raw = json.dumps(normalized, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def _to_local_xy_m(
    lat: float, lon: float, ref_lat: float, ref_lon: float
) -> Tuple[float, float]:
    meters_per_deg_lon = METERS_PER_DEG_LAT * max(0.01, math.cos(math.radians(ref_lat)))
    return (lon - ref_lon) * meters_per_deg_lon, (lat - ref_lat) * METERS_PER_DEG_LAT


def _point_to_segment_distance_m(
    point: Tuple[float, float],
    seg_start: List[float],
    seg_end: List[float],
) -> float:
    ref_lat, ref_lon = point
    ax, ay = _to_local_xy_m(seg_start[0], seg_start[1], ref_lat, ref_lon)
    bx, by = _to_local_xy_m(seg_end[0], seg_end[1], ref_lat, ref_lon)
    abx, aby = bx - ax, by - ay
    ab_len_sq = abx * abx + aby * aby
    if ab_len_sq <= 1e-9:
        return math.hypot(ax, ay)
    t = max(0.0, min(1.0, (-(ax * abx + ay * aby)) / ab_len_sq))
    cx, cy = ax + t * abx, ay + t * aby
    return math.hypot(cx, cy)


def _intersected_blockages(
    geometry: List[List[float]], avoid_zones: Optional[List[Dict[str, Any]]]
) -> List[Dict[str, Any]]:
    if not geometry or not avoid_zones:
        return []
    hits: List[Dict[str, Any]] = []
    for zone in avoid_zones:
        center = (float(zone["latitude"]), float(zone["longitude"]))
        radius_m = float(zone.get("radius_m", 80.0))
        hit = False
        if len(geometry) == 1:
            hit = _point_to_segment_distance_m(center, geometry[0], geometry[0]) <= radius_m
        else:
            for idx in range(len(geometry) - 1):
                if _point_to_segment_distance_m(center, geometry[idx], geometry[idx + 1]) <= radius_m:
                    hit = True
                    break
        if hit:
            hits.append(zone)
    return hits


def _compute_detour_waypoints(
    origin: Tuple[float, float],
    destination: Tuple[float, float],
    blockage: Dict[str, Any],
    multiplier: float = 1.8,
) -> List[Tuple[float, float]]:
    b_lat = float(blockage["latitude"])
    b_lon = float(blockage["longitude"])
    offset_m = float(blockage.get("radius_m", 80.0)) * multiplier

    ox, oy = _to_local_xy_m(origin[0], origin[1], b_lat, b_lon)
    dx, dy = _to_local_xy_m(destination[0], destination[1], b_lat, b_lon)
    vx, vy = dx - ox, dy - oy
    norm = math.hypot(vx, vy)
    if norm < 1e-3:
        ux, uy = 1.0, 0.0
    else:
        ux, uy = vx / norm, vy / norm

    meters_per_deg_lon = METERS_PER_DEG_LAT * max(0.01, math.cos(math.radians(b_lat)))
    waypoints: List[Tuple[float, float]] = []
    for px, py in ((-uy, ux), (uy, -ux)):
        wp_lat = b_lat + (py * offset_m) / METERS_PER_DEG_LAT
        wp_lon = b_lon + (px * offset_m) / meters_per_deg_lon
        waypoints.append((round(wp_lat, 6), round(wp_lon, 6)))
    return waypoints


def _build_avoid_polygons(avoid_zones: List[Dict[str, Any]], sides: int = 12) -> Dict[str, Any]:
    polygons: List[List[List[List[float]]]] = []
    for zone in avoid_zones:
        b_lat = float(zone["latitude"])
        b_lon = float(zone["longitude"])
        radius_m = float(zone.get("radius_m", 80.0))
        meters_per_deg_lon = METERS_PER_DEG_LAT * max(0.01, math.cos(math.radians(b_lat)))
        ring: List[List[float]] = []
        for idx in range(sides):
            angle = (2.0 * math.pi * idx) / sides
            lat = b_lat + (math.sin(angle) * radius_m) / METERS_PER_DEG_LAT
            lon = b_lon + (math.cos(angle) * radius_m) / meters_per_deg_lon
            ring.append([round(lon, 6), round(lat, 6)])
        ring.append(ring[0])
        polygons.append([ring])
    return {"type": "MultiPolygon", "coordinates": polygons}


class IExternalDistancePort(ABC):
    @abstractmethod
    def get_driving_distance_km(
        self, origin: Tuple[float, float], destination: Tuple[float, float]
    ) -> float:
        pass

    @abstractmethod
    def get_road_leg(
        self,
        origin: Tuple[float, float],
        destination: Tuple[float, float],
        avoid_zones: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        pass


class OSRMRoadRoutingClient:
    def __init__(
        self,
        base_url: str = DEFAULT_OSRM_BASE_URL,
        timeout_seconds: float = 6.0,
        http_client: Optional[httpx.Client] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self._http_client = http_client

    def fetch_routes(
        self,
        waypoints_lat_lon: List[Tuple[float, float]],
        alternatives: bool = True,
    ) -> List[Dict[str, Any]]:
        coords = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in waypoints_lat_lon)
        url = f"{self.base_url}/route/v1/driving/{coords}"
        params = {
            "overview": "full",
            "geometries": "geojson",
            "alternatives": "true" if alternatives else "false",
        }
        if self._http_client is not None:
            response = self._http_client.get(url, params=params, timeout=self.timeout_seconds)
        else:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.get(url, params=params)
        response.raise_for_status()
        payload = response.json()
        if payload.get("code") != "Ok" or not payload.get("routes"):
            raise ValueError("Respuesta OSRM sin rutas válidas")

        parsed: List[Dict[str, Any]] = []
        for route in payload["routes"]:
            raw_coords = route.get("geometry", {}).get("coordinates", [])
            geometry = _geojson_to_lat_lon(raw_coords)
            if not geometry:
                geometry = [[lat, lon] for lat, lon in waypoints_lat_lon]
            parsed.append(
                {
                    "distance_km": round(float(route.get("distance", 0.0)) / 1000.0, 3),
                    "duration_min": round(float(route.get("duration", 0.0)) / 60.0, 1),
                    "geometry": geometry,
                }
            )
        return parsed


class OpenRouteServiceGeoJSONClient:
    def __init__(
        self,
        api_key: str = DEFAULT_DEMO_ORS_KEY,
        timeout_seconds: float = 6.0,
        http_client: Optional[httpx.Client] = None,
    ):
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self._http_client = http_client

    def fetch_directions(
        self,
        origin_lon_lat: List[float],
        destination_lon_lat: List[float],
        avoid_polygons: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        body: Dict[str, Any] = {"coordinates": [origin_lon_lat, destination_lon_lat]}
        if avoid_polygons:
            body["options"] = {"avoid_polygons": avoid_polygons}
        headers = {"Authorization": self.api_key, "Content-Type": "application/json"}
        if self._http_client is not None:
            response = self._http_client.post(
                ORS_DIRECTIONS_URL,
                json=body,
                headers=headers,
                timeout=self.timeout_seconds,
            )
        else:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(ORS_DIRECTIONS_URL, json=body, headers=headers)
        response.raise_for_status()
        payload = response.json()
        features = payload.get("features") or []
        if not features:
            raise ValueError("Respuesta ORS sin features válidas")
        feature = features[0]
        summary = feature.get("properties", {}).get("summary", {})
        raw_coords = feature.get("geometry", {}).get("coordinates", [])
        geometry = _geojson_to_lat_lon(raw_coords)
        if not geometry:
            geometry = [
                [origin_lon_lat[1], origin_lon_lat[0]],
                [destination_lon_lat[1], destination_lon_lat[0]],
            ]
        return {
            "distance_km": round(float(summary.get("distance", 0.0)) / 1000.0, 3),
            "duration_min": round(float(summary.get("duration", 0.0)) / 60.0, 1),
            "geometry": geometry,
        }

    def fetch_route_metrics(
        self,
        origin_lon_lat: List[float],
        destination_lon_lat: List[float],
    ) -> Dict[str, Any]:
        lon1, lat1 = origin_lon_lat
        lon2, lat2 = destination_lon_lat
        distance_meters = _haversine_km(lat1, lon1, lat2, lon2) * 1000.0 * 1.28
        duration_seconds = distance_meters / 8.33
        return {
            "routes": [
                {
                    "summary": {
                        "distance": round(distance_meters, 2),
                        "duration": round(duration_seconds, 1),
                    }
                }
            ],
            "metadata": {
                "engine": "OpenRouteServiceGeoJSONClient",
                "coordinate_order": "lon_lat",
            },
        }


class OpenRouteServiceAdapter(IExternalDistancePort):
    def __init__(
        self,
        api_key: str = DEFAULT_DEMO_ORS_KEY,
        client: Optional[OpenRouteServiceGeoJSONClient] = None,
        osrm_base_url: str = DEFAULT_OSRM_BASE_URL,
        timeout_seconds: float = 6.0,
        osrm_client: Optional[OSRMRoadRoutingClient] = None,
        max_cache_size: int = 512,
        cache_ttl_seconds: float = 300.0,
        cache_store: Optional["OrderedDict[Tuple[Any, ...], Tuple[float, Dict[str, Any]]]"] = None,
    ):
        self.api_key = api_key
        self._has_custom_client = client is not None
        self._client = client or OpenRouteServiceGeoJSONClient(
            api_key=api_key, timeout_seconds=timeout_seconds
        )
        self._osrm_client = osrm_client or OSRMRoadRoutingClient(
            base_url=osrm_base_url, timeout_seconds=timeout_seconds
        )
        self._max_cache_size = max_cache_size
        self._cache_ttl_seconds = cache_ttl_seconds
        self._cache: "OrderedDict[Tuple[Any, ...], Tuple[float, Dict[str, Any]]]" = (
            cache_store if cache_store is not None else OrderedDict()
        )

    def _cache_get(self, key: Tuple[Any, ...]) -> Optional[Dict[str, Any]]:
        if key not in self._cache:
            return None
        expires_at, cached = self._cache[key]
        if time.monotonic() > expires_at:
            self._cache.pop(key, None)
            return None
        self._cache.move_to_end(key)
        return {
            "distance_km": cached["distance_km"],
            "duration_min": cached["duration_min"],
            "geometry": [list(pt) for pt in cached["geometry"]],
            "source": cached["source"],
            "detour_applied": cached["detour_applied"],
            "avoided_blockages": list(cached.get("avoided_blockages", [])),
        }

    def _cache_put(self, key: Tuple[Any, ...], value: Dict[str, Any]) -> None:
        if value.get("source") == "fallback_estimated":
            return
        stored = {
            "distance_km": value["distance_km"],
            "duration_min": value["duration_min"],
            "geometry": [list(pt) for pt in value["geometry"]],
            "source": value["source"],
            "detour_applied": value["detour_applied"],
            "avoided_blockages": list(value.get("avoided_blockages", [])),
        }
        self._cache[key] = (time.monotonic() + self._cache_ttl_seconds, stored)
        self._cache.move_to_end(key)
        while len(self._cache) > self._max_cache_size:
            self._cache.popitem(last=False)

    def _fallback_leg(
        self,
        origin: Tuple[float, float],
        destination: Tuple[float, float],
        avoid_zones: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        direct_geometry = [[origin[0], origin[1]], [destination[0], destination[1]]]
        hits = _intersected_blockages(direct_geometry, avoid_zones)
        if hits:
            detour_options: List[Tuple[int, float, List[List[float]]]] = []
            for mult in (1.8, 2.6):
                for wp in _compute_detour_waypoints(origin, destination, hits[0], multiplier=mult):
                    geom = [[origin[0], origin[1]], [wp[0], wp[1]], [destination[0], destination[1]]]
                    rem_hits = len(_intersected_blockages(geom, avoid_zones))
                    d_km = (
                        _haversine_km(origin[0], origin[1], wp[0], wp[1])
                        + _haversine_km(wp[0], wp[1], destination[0], destination[1])
                    ) * 1.28
                    detour_options.append((rem_hits, d_km, geom))
            if detour_options:
                _, best_km, best_geom = min(detour_options, key=lambda item: (item[0], item[1]))
                distance_km = round(best_km, 3)
                duration_min = round((distance_km / 22.0) * 60.0, 1)
                return {
                    "distance_km": distance_km,
                    "duration_min": duration_min,
                    "geometry": best_geom,
                    "source": "fallback_estimated",
                    "detour_applied": True,
                    "avoided_blockages": [str(z["label"]) for z in hits],
                }

        distance_km = round(_haversine_km(origin[0], origin[1], destination[0], destination[1]) * 1.28, 3)
        duration_min = round((distance_km / 22.0) * 60.0, 1)
        return {
            "distance_km": distance_km,
            "duration_min": duration_min,
            "geometry": direct_geometry,
            "source": "fallback_estimated",
            "detour_applied": False,
            "avoided_blockages": [],
        }

    def _resolve_osrm_leg(
        self,
        origin: Tuple[float, float],
        destination: Tuple[float, float],
        avoid_zones: Optional[List[Dict[str, Any]]],
    ) -> Dict[str, Any]:
        routes = self._osrm_client.fetch_routes([origin, destination], alternatives=True)
        primary = routes[0]
        if not avoid_zones:
            return {
                **primary,
                "source": "osrm_street_network",
                "detour_applied": False,
                "avoided_blockages": [],
            }

        primary_hits = _intersected_blockages(primary["geometry"], avoid_zones)
        if not primary_hits:
            return {
                **primary,
                "source": "osrm_street_network",
                "detour_applied": False,
                "avoided_blockages": [],
            }

        avoided_labels = [str(z["label"]) for z in primary_hits]

        clean_alternatives = [
            alt for alt in routes[1:] if not _intersected_blockages(alt["geometry"], avoid_zones)
        ]
        if clean_alternatives:
            best_alt = min(clean_alternatives, key=lambda r: r["distance_km"])
            return {
                **best_alt,
                "source": "osrm_street_network",
                "detour_applied": True,
                "avoided_blockages": avoided_labels,
            }

        detour_candidates: List[Dict[str, Any]] = []
        for mult in (1.8, 2.6):
            for waypoint in _compute_detour_waypoints(origin, destination, primary_hits[0], multiplier=mult):
                try:
                    detour_routes = self._osrm_client.fetch_routes(
                        [origin, waypoint, destination], alternatives=False
                    )
                    detour_candidates.extend(detour_routes)
                except Exception:
                    continue
            if any(not _intersected_blockages(cand["geometry"], avoid_zones) for cand in detour_candidates):
                break

        clean_detours = [
            cand for cand in detour_candidates if not _intersected_blockages(cand["geometry"], avoid_zones)
        ]
        if clean_detours:
            best_detour = min(clean_detours, key=lambda r: r["distance_km"])
            return {
                **best_detour,
                "source": "osrm_street_network",
                "detour_applied": True,
                "avoided_blockages": avoided_labels,
            }

        if detour_candidates:
            best_partial = min(
                detour_candidates,
                key=lambda r: (len(_intersected_blockages(r["geometry"], avoid_zones)), r["distance_km"]),
            )
            if len(_intersected_blockages(best_partial["geometry"], avoid_zones)) < len(primary_hits):
                return {
                    **best_partial,
                    "source": "osrm_street_network",
                    "detour_applied": True,
                    "avoided_blockages": avoided_labels,
                }

        return {
            **primary,
            "source": "osrm_street_network",
            "detour_applied": False,
            "avoided_blockages": [],
        }

    def get_road_leg(
        self,
        origin: Tuple[float, float],
        destination: Tuple[float, float],
        avoid_zones: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        if abs(origin[0] - destination[0]) < 1e-7 and abs(origin[1] - destination[1]) < 1e-7:
            return {
                "distance_km": 0.0,
                "duration_min": 0.0,
                "geometry": [[origin[0], origin[1]]],
                "source": "osrm_street_network",
                "detour_applied": False,
                "avoided_blockages": [],
            }

        cache_key = (
            round(origin[0], 5),
            round(origin[1], 5),
            round(destination[0], 5),
            round(destination[1], 5),
            _avoid_zones_fingerprint(avoid_zones),
        )
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        result: Optional[Dict[str, Any]] = None

        if self._has_custom_client and hasattr(self._client, "fetch_route_metrics"):
            try:
                payload = self._client.fetch_route_metrics(
                    [origin[1], origin[0]], [destination[1], destination[0]]
                )
                route0 = payload["routes"][0]
                summary = route0["summary"]
                raw_coords = route0.get("geometry", {}).get("coordinates", [])
                geometry = _geojson_to_lat_lon(raw_coords) if raw_coords else [
                    [origin[0], origin[1]],
                    [destination[0], destination[1]],
                ]
                result = {
                    "distance_km": round(float(summary["distance"]) / 1000.0, 3),
                    "duration_min": round(float(summary.get("duration", 0.0)) / 60.0, 1),
                    "geometry": geometry,
                    "source": "ors_street_network",
                    "detour_applied": False,
                    "avoided_blockages": [],
                }
            except Exception:
                result = None

        if result is None and _has_real_api_key(self.api_key):
            try:
                avoid_polygons = _build_avoid_polygons(avoid_zones) if avoid_zones else None
                ors_route = self._client.fetch_directions(
                    [origin[1], origin[0]],
                    [destination[1], destination[0]],
                    avoid_polygons=avoid_polygons,
                )
                result = {
                    **ors_route,
                    "source": "ors_street_network",
                    "detour_applied": bool(avoid_zones),
                    "avoided_blockages": [str(z["label"]) for z in (avoid_zones or [])],
                }
            except Exception:
                result = None

        if result is None:
            try:
                result = self._resolve_osrm_leg(origin, destination, avoid_zones)
            except Exception:
                result = self._fallback_leg(origin, destination, avoid_zones)

        self._cache_put(cache_key, result)
        return result

    def get_driving_distance_km(
        self, origin: Tuple[float, float], destination: Tuple[float, float]
    ) -> float:
        leg = self.get_road_leg(origin, destination)
        return float(leg["distance_km"])


RealRoadNetworkAdapter = OpenRouteServiceAdapter

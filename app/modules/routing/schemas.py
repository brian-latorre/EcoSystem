from enum import Enum
from typing import List
from pydantic import BaseModel, Field


class RoutingModeEnum(str, Enum):
    HAVERSINE = "haversine"
    ROAD = "road"
    TWO_OPT = "two_opt"


class RouteStopResponse(BaseModel):
    sequence_order: int = Field(..., description="Orden secuencial de visita")
    container_id: int = Field(..., description="Identificador único del contenedor")
    container_code: str = Field(..., description="Código patrimonial del contenedor")
    address: str = Field(..., description="Dirección física o referencia del punto")
    latitude: float = Field(..., ge=-90.0, le=90.0, description="Latitud en WGS84")
    longitude: float = Field(..., ge=-180.0, le=180.0, description="Longitud en WGS84")
    leg_distance_km: float = Field(..., ge=0.0, description="Distancia del tramo actual en km")
    estimated_arrival_min: float = Field(..., ge=0.0, description="Tiempo acumulado estimado en minutos")


class RoutePlanResponse(BaseModel):
    algorithm: str = Field(..., description="Estrategia algorítmica GoF ejecutada")
    total_stops: int = Field(..., ge=0, description="Cantidad total de contenedores visitados")
    total_distance_km: float = Field(..., ge=0.0, description="Distancia total recorrida del circuito en km")
    estimated_total_minutes: float = Field(..., ge=0.0, description="Duración estimada del recorrido en minutos")
    ordered_stops: List[RouteStopResponse] = Field(
        default_factory=list, description="Lista secuencial de paradas"
    )
    route_geometry: List[List[float]] = Field(
        default_factory=list, description="Polilínea completa [lat, lon] del recorrido"
    )
    return_geometry: List[List[float]] = Field(
        default_factory=list, description="Polilínea [lat, lon] de regreso al depósito"
    )
    routing_source: str = Field(
        default="haversine_geodesic", description="Motor de cálculo empleado"
    )
    savings_vs_baseline_km: float = Field(
        default=0.0, ge=0.0, description="Ahorro en km frente a línea base Nearest Neighbor"
    )


class RouteMonitoringContainersCount(BaseModel):
    total: int = 0
    disponibles: int = 0
    llenos: int = 0
    inactivos: int = 0


class RouteMonitoringSummaryResponse(BaseModel):
    ordered_stops: List[RouteStopResponse] = Field(default_factory=list)
    total_stops: int = 0
    total_distance_km: float = 0.0
    estimated_total_minutes: float = 0.0
    route_geometry: List[List[float]] = Field(default_factory=list)
    return_geometry: List[List[float]] = Field(default_factory=list)
    containers_status: RouteMonitoringContainersCount

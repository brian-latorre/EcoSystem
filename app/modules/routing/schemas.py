from datetime import datetime
from enum import Enum
from typing import List
from pydantic import BaseModel, ConfigDict, Field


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
    active_blockages_count: int = Field(
        default=0, ge=0, description="Cantidad de bloqueos viales activos considerados"
    )
    avoided_blockages: List[str] = Field(
        default_factory=list, description="Etiquetas de bloqueos viales evadidos con desvío"
    )
    savings_vs_baseline_km: float = Field(
        default=0.0, ge=0.0, description="Ahorro en km frente a línea base Nearest Neighbor"
    )


class RoadBlockageCreate(BaseModel):
    label: str = Field(..., min_length=2, max_length=160, description="Motivo o ubicación del bloqueo")
    latitude: float = Field(..., ge=-90.0, le=90.0, description="Latitud WGS84 del bloqueo")
    longitude: float = Field(..., ge=-180.0, le=180.0, description="Longitud WGS84 del bloqueo")
    radius_m: float = Field(default=80.0, ge=20.0, le=400.0, description="Radio de exclusión en metros")


class RoadBlockageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    label: str
    latitude: float
    longitude: float
    radius_m: float
    is_active: bool
    created_at: datetime

from typing import List, Optional
from fastapi import (APIRouter, Depends, Query, HTTPException, status)
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.modules.auth.dependencies import get_current_user, require_roles
from app.modules.auth.models import UserRole
from app.modules.containers.schemas import (
    ContainerCreate,
    ContainerResponse,
    ContainerThresholdUpdate,
    ContainerUpdate,
)
from app.modules.containers.repository import ContainerRepository
from pydantic import BaseModel, Field
from app.modules.containers.adapters import GeoJsonContainerAdapter
from app.modules.containers.flyweight import ContainerFlyweightFactory
from app.modules.containers.service import ContainerThresholdService

router = APIRouter(
    prefix="/containers",
    tags=["Gestión Geoespacial de Contenedores"]
)

CALIBRATION_ROLES = (UserRole.ADMIN, UserRole.COORDINADOR)
ADMIN_ROLES = (*CALIBRATION_ROLES, UserRole.SUPERVISOR)


def check_calibration_access(payload: ContainerCreate | ContainerUpdate, user: dict):
    if "report_threshold" in payload.model_fields_set and user["role"] not in CALIBRATION_ROLES:
        raise HTTPException(status_code=403, detail="Sin permiso para calibrar contenedores")


# GET: Contenedores cercanos en GeoJSON
class ReportFullInput(BaseModel):
    citizen_id: Optional[int] = Field(default=None, gt=0)

# POST: Registrar un nuevo contenedor
@router.post(
    "/",
    response_model=ContainerResponse,
    status_code=status.HTTP_201_CREATED
)

def create_container(
    payload: ContainerCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(require_roles(*ADMIN_ROLES)),
):
    check_calibration_access(payload, user)
    repo = ContainerRepository(db)
    return repo.create(payload)

# GET: Listar todos los contenedores
@router.get(
    "/",
    response_model=List[ContainerResponse]
)

def list_containers(
    db: Session = Depends(get_db)
):
    repo = ContainerRepository(db)
    return repo.list_all()

# GET: Buscar contenedores cercanos
@router.get(
    "/nearby",
    response_model=List[ContainerResponse]
)

def get_nearby_containers(
    lat: float = Query(-12.033, ge=-90.0, le=90.0),
    lon: float = Query(-77.029, ge=-180.0, le=180.0),
    radius_m: float = Query(
        2500.0,
        ge=100.0,
        le=10000.0
    ),
    db: Session = Depends(get_db)
):
    repo = ContainerRepository(db)

    return repo.find_nearby(
        lat=lat,
        lon=lon,
        radius_m=radius_m
    )

# PUT: Actualizar un contenedor existente
@router.put(
    "/{container_id}",
    response_model=ContainerResponse,
    status_code=status.HTTP_200_OK
)

def update_container(
    container_id: int,
    payload: ContainerUpdate,
    db: Session = Depends(get_db),
    user: dict = Depends(require_roles(*ADMIN_ROLES)),
):
    check_calibration_access(payload, user)
    return ContainerThresholdService(db).update_container(container_id, payload)


# DELETE: Desactivar un contenedor
@router.delete(
    "/{container_id}",
    status_code=status.HTTP_204_NO_CONTENT
)

def delete_container(
    container_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ADMIN_ROLES)),
):
    repo = ContainerRepository(db)

    deleted = repo.soft_delete(container_id)

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contenedor no encontrado o ya inactivo"
        )

@router.get("/flyweight-specs")
def get_container_flyweight_specs():
    specs = ContainerFlyweightFactory.list_known_specs()
    return {
        "pattern": "Flyweight",
        "pool_size": ContainerFlyweightFactory.pool_size(),
        "specs": specs,
    }


@router.get("/nearby/geojson")
def get_nearby_containers_geojson(
    lat: float = Query(-12.033, ge=-90.0, le=90.0),
    lon: float = Query(-77.029, ge=-180.0, le=180.0),
    radius_m: float = Query(
        2500.0,
        ge=100.0,
        le=10000.0
    ),
    db: Session = Depends(get_db)
):
    repo = ContainerRepository(db)

    containers = repo.find_nearby(
        lat=lat,
        lon=lon,
        radius_m=radius_m
    )

    return GeoJsonContainerAdapter.to_feature_collection(containers)

@router.patch(
    "/{container_id}/threshold",
    response_model=ContainerResponse,
    status_code=status.HTTP_200_OK,
)
def update_container_threshold(
    container_id: int,
    payload: ContainerThresholdUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CALIBRATION_ROLES)),
):
    service = ContainerThresholdService(db)
    return service.update_container_threshold(
        container_id=container_id,
        report_threshold=payload.report_threshold,
    )


# POST: Reportar un contenedor lleno
@router.post(
    "/{container_id}/report-full",
    status_code=status.HTTP_200_OK
)
def report_container_full(
    container_id: int,
    payload: ReportFullInput,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    effective_citizen_id = (
        payload.citizen_id if payload.citizen_id is not None else current_user["user_id"]
    )
    if (
        current_user.get("role") == UserRole.CIUDADANO.value
        and payload.citizen_id is not None
        and payload.citizen_id != current_user["user_id"]
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El citizen_id no coincide con el usuario autenticado",
        )
    service = ContainerThresholdService(db)

    return service.report_container_full(
        container_id=container_id,
        citizen_id=effective_citizen_id
    )
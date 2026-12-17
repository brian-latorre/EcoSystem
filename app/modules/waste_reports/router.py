import re
from pathlib import Path
from fastapi.responses import FileResponse
from sqlalchemy import select, or_
from app.core.config import get_settings
from app.modules.waste_reports.models import (
    AbandonedWasteReport,
    WasteReportImage
)
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.media import InvalidImageError
from app.modules.auth.dependencies import get_current_user, require_roles
from app.modules.auth.models import UserRole
from app.modules.waste_reports.schemas import (WasteReportCreate, WasteReportResponse)
from app.modules.waste_reports.service import (WasteReportService, WasteReportNotFound,
    WasteReportAlreadyResolved, InvalidWasteReportLocation)

router = APIRouter(
    prefix="/waste-reports",
    tags=["Waste Reports"]
)


def get_waste_report_service(db: Session = Depends(get_db)) -> WasteReportService:
    return WasteReportService(db)


@router.post(
    "/",
    response_model=WasteReportResponse,
    status_code=201
)
def create_report(
    payload: WasteReportCreate,
    service: WasteReportService = Depends(get_waste_report_service),
    current_user: dict = Depends(get_current_user),
):
    if (
        current_user.get("role") == UserRole.CIUDADANO.value
        and payload.citizen_id != current_user["user_id"]
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El citizen_id no coincide con el usuario autenticado",
        )
    try:
        return service.create_waste_report(payload)

    except (
        InvalidWasteReportLocation,
        InvalidImageError
    ) as exc:

        raise HTTPException(
            status_code=422,
            detail=str(exc)
        ) from exc

@router.get(
    "/pending",
    response_model=List[WasteReportResponse]
)
def get_pending_reports(
    service: WasteReportService = Depends(get_waste_report_service),
    _: dict = Depends(get_current_user),
):
    return service.list_reports(
        status_filter="PENDIENTE"
    )


@router.patch(
    "/{report_id}/resolve",
    response_model=WasteReportResponse
)
def resolve_report(
    report_id: int,
    service: WasteReportService = Depends(get_waste_report_service),
    _: dict = Depends(require_roles(UserRole.ADMIN, UserRole.COORDINADOR)),
):
    try:
        return service.resolve_report(report_id)
    except WasteReportNotFound as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc)
        ) from exc
    except WasteReportAlreadyResolved as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc)
        ) from exc

@router.get("/images/{filename}")
def get_waste_report_image(
    filename: str,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):

    # 1. Validar que el nombre corresponda al formato generado
    if not re.fullmatch(r"[a-f0-9]{32}\.webp", filename):
        raise HTTPException(
            status_code=404,
            detail="Imagen no encontrada"
        )

    # 2. Verificar que la imagen esté registrada
    image = db.scalar(
        select(WasteReportImage).where(
            WasteReportImage.file_path == filename
        )
    )

    if image is None:
        raise HTTPException(
            status_code=404,
            detail="Imagen no encontrada"
        )

    # 3. Verificar que exista una denuncia asociada
    image_url = (
        f"{get_settings().API_V1_STR}"
        f"/waste-reports/images/{filename}"
    )

    stmt = select(AbandonedWasteReport.id).where(
        AbandonedWasteReport.photo_evidence_url == image_url
    )

    # Si el usuario no es ADMIN o COORDINADOR, restringir a denuncias pendientes o propias
    if current_user.get("role") not in (
        UserRole.ADMIN.value,
        UserRole.COORDINADOR.value
    ):
        stmt = stmt.where(
            or_(
                AbandonedWasteReport.status == "PENDIENTE",
                AbandonedWasteReport.citizen_id
                == current_user["user_id"]
            )
        )

    if db.scalar(stmt.limit(1)) is None:
        raise HTTPException(
            status_code=404,
            detail="Imagen no encontrada"
        )

    # 4. Obtener la ruta física
    directory = Path(
        get_settings().MEDIA_UPLOAD_DIR
    ).resolve()

    file_path = (directory / filename).resolve()

    # 5. Comprobar que el archivo esté dentro del directorio
    if file_path.parent != directory or not file_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Imagen no encontrada"
        )

    # 6. Retornar la fotografía
    return FileResponse(
        path=file_path,
        media_type="image/webp",
        headers={
            "Cache-Control": "private, no-store"
        }
    )
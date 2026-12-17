from typing import List, Optional
from sqlalchemy.orm import Session
from app.modules.containers.repository import ContainerRepository
from app.modules.waste_reports.repository import WasteReportRepository
from app.modules.waste_reports.schemas import WasteReportCreate
from app.core.config import get_settings
from app.core.media import prepare_image
from app.modules.waste_reports.media_repository import (
    WasteReportMediaRepository
)

class WasteReportError(Exception):
    pass


class WasteReportNotFound(WasteReportError):
    pass


class WasteReportAlreadyResolved(WasteReportError):
    pass


class InvalidWasteReportLocation(WasteReportError):
    pass


class WasteReportService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = WasteReportRepository(db)
        self.container_repo = ContainerRepository(db)
        self.media_repo = WasteReportMediaRepository(db)

    def create_waste_report(self, payload: WasteReportCreate):

        # 1. Validar que la ubicación esté dentro del Rímac
        is_valid = self.container_repo.is_within_rimac(
            payload.latitude,
            payload.longitude
        )

        if not is_valid:
            raise InvalidWasteReportLocation(
                "La ubicación debe estar dentro del Rímac"
            )

        # 2. Procesar y optimizar la fotografía
        prepared_image = prepare_image(
            payload.photo_evidence_url
        )

        image_record = None
        created = False

        try:

            # 3. Almacenar o reutilizar la fotografía
            image_record, created = self.media_repo.get_or_create(
                prepared_image
            )

            # 4. Construir la URL de acceso
            image_url = (
                f"{get_settings().API_V1_STR}"
                f"/waste-reports/images/{image_record.file_path}"
            )

            # 5. Sustituir el Base64 por la ruta de acceso
            optimized_payload = payload.model_copy(
                update={
                    "photo_evidence_url": image_url
                }
            )

            # 6. Registrar la denuncia sin confirmar aún
            report = self.repo.create(
                optimized_payload,
                commit=False
            )

        except Exception:
            self.db.rollback()

            # Eliminar únicamente archivos recién creados
            if created and image_record is not None:

                file_path = (
                    self.media_repo.upload_dir
                    / image_record.file_path
                )

                file_path.unlink(missing_ok=True)

            raise

        # 7. Confirmar la denuncia y los metadatos
        try:
            self.db.commit()

        except Exception:
            self.db.rollback()
            raise

        self.db.refresh(report)

        return report

    def list_reports(self, status_filter: Optional[str] = None) -> List:

        return self.repo.find_all(
            status_filter=status_filter
        )

    def resolve_report(self, report_id: int):
        report = self.repo.find_by_id(report_id, lock=True)

        if report is None:
            raise WasteReportNotFound(
                "La denuncia no existe"
            )

        if report.status == "ATENDIDA":
            raise WasteReportAlreadyResolved(
                "La denuncia ya fue atendida"
            )

        return self.repo.update_status(
            report_id,
            "ATENDIDA"
        )
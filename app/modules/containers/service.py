import logging
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.modules.containers.models import (Container, ContainerCitizenReport, ContainerFullEvent)
from app.modules.containers.repository import ContainerRepository
from app.modules.containers.schemas import ContainerUpdate
from app.modules.governance.models import SystemParameterPolicy

logger = logging.getLogger("ecosystem.containers")

# Clase de servicio para manejar la lógica de reportes de contenedores
class ContainerThresholdService:

    def __init__(self, db: Session):
        self.db = db
        self.settings = get_settings()

    def _resolve_report_threshold(self, container: Container | None = None) -> int:
        if (
            container is not None
            and container.report_threshold is not None
            and container.report_threshold >= 1
        ):
            return int(container.report_threshold)
        try:
            with self.db.begin_nested():
                policy = self.db.scalar(
                    select(SystemParameterPolicy).where(
                        SystemParameterPolicy.param_key == "DEFAULT_CONTAINER_REPORT_THRESHOLD"
                    )
                )
                if policy is not None and policy.param_value >= 1:
                    return int(policy.param_value)
        except Exception as exc:
            logger.warning("No se pudo leer umbral global de gobernanza: %s", exc)
        return self.settings.DEFAULT_CONTAINER_REPORT_THRESHOLD

    def update_container(self, container_id: int, payload: ContainerUpdate) -> Container:
        container = ContainerRepository(self.db).prepare_update(container_id, payload)
        if container is None:
            raise HTTPException(status_code=404, detail="Contenedor no encontrado o inactivo")
        if "report_threshold" in payload.model_fields_set:
            self._apply_threshold(container, payload.report_threshold)
        return self._save_container(container)

    def update_container_threshold(
        self,
        container_id: int,
        report_threshold: int | None,
    ) -> Container:
        container = self.db.get(Container, container_id, with_for_update=True, populate_existing=True)
        if container is None or container.status == "INACTIVO":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Contenedor no encontrado o inactivo",
            )

        self._apply_threshold(container, report_threshold)
        return self._save_container(container)

    def _apply_threshold(self, container: Container, report_threshold: int | None) -> None:
        container.report_threshold = report_threshold
        effective_threshold = self._resolve_report_threshold(container)

        if (
            container.status == "DISPONIBLE"
            and container.current_reports_count >= effective_threshold
        ):
            container.status = "LLENO"
            self.db.add(
                ContainerFullEvent(
                    container_id=container.id,
                    event_type="container.full",
                )
            )

    def _save_container(self, container: Container) -> Container:
        try:
            self.db.commit()
            self.db.refresh(container)
        except Exception:
            self.db.rollback()
            raise
        return container

    def report_container_full(self,
        container_id: int,
        citizen_id: int) -> dict:

        if citizen_id <= 0:
            raise HTTPException(
                status_code=422,
                detail="El identificador del ciudadano debe ser positivo"
            )

        # Bloquear el contenedor para evitar condiciones de carrera
        container = self.db.scalar(
            select(Container)
            .where(Container.id == container_id)
            .with_for_update()
        )

        if container is None or container.status == "INACTIVO":
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Contenedor no encontrado o inactivo"
            )

        if container.status == "LLENO":
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="El contenedor ya se encuentra lleno"
            )

        # Comprobar si el ciudadano ya votó
        duplicate = self.db.scalar(
            select(ContainerCitizenReport).where(
                ContainerCitizenReport.container_id == container_id,
                ContainerCitizenReport.citizen_id == citizen_id
            )
        )

        if duplicate:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="El ciudadano ya reportó este contenedor"
            )

        vote = ContainerCitizenReport(
            container_id=container_id,
            citizen_id=citizen_id
        )

        threshold = self._resolve_report_threshold(container)

        try:
            self.db.add(vote)

            container.current_reports_count += 1

            if container.current_reports_count >= threshold:
                container.status = "LLENO"

                event = ContainerFullEvent(
                    container_id=container_id,
                    event_type="container.full"
                )
                self.db.add(event)

            self.db.commit()
            self.db.refresh(container)

        except Exception:
            self.db.rollback()
            raise

        return {
            "container_code": container.code,
            "reports_registered": container.current_reports_count,
            "threshold_required": threshold,
            "current_status": container.status,
            "ready_for_tsp_collection": container.status == "LLENO"
        }
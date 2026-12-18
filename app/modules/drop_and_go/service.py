from typing import Dict, List
from sqlalchemy.orm import Session

from app.modules.drop_and_go.models import CitizenAlertNotification, DropAndGoRequest
from app.modules.drop_and_go.observers import (
    CitizenSectorAlertObserver,
    CollectionEventSubject,
    ContainerCounterResetObserver,
    PackageStatusCollectedObserver,
)
from app.modules.drop_and_go.repository import DropAndGoRepository
from app.modules.drop_and_go.schemas import DropAndGoBatchCreateInput, DropAndGoCreateInput


class DropAndGoService:
    def __init__(self, db: Session):
        self._db = db
        self._repo = DropAndGoRepository(db)

    def create_request(self, payload: DropAndGoCreateInput) -> DropAndGoRequest:
        return self._repo.create(payload)

    def create_batch_requests(self, payload: DropAndGoBatchCreateInput) -> List[DropAndGoRequest]:
        return self._repo.create_batch(payload)

    def get_citizen_requests(self, citizen_id: int) -> List[DropAndGoRequest]:
        return self._repo.get_by_citizen(citizen_id)

    def get_citizen_notifications(
        self, citizen_id: int, limit: int = 20
    ) -> List[CitizenAlertNotification]:
        return self._repo.get_notifications_by_citizen(citizen_id, limit=limit)

    def mark_container_emptied(self, container_code: str) -> Dict[str, str]:
        subject = CollectionEventSubject()
        subject.attach(ContainerCounterResetObserver())
        subject.attach(PackageStatusCollectedObserver())
        subject.notify(
            self._db,
            {
                "event_type": "CONTAINER_EMPTIED",
                "container_code": container_code,
            },
        )
        return {
            "status": "success",
            "message": (
                f"Contenedor {container_code} vaciado "
                "y solicitudes actualizadas."
            ),
        }

    def announce_truck_arrival(self, zone_sector: str) -> Dict[str, str]:
        subject = CollectionEventSubject()
        subject.attach(CitizenSectorAlertObserver())
        subject.notify(
            self._db,
            {
                "event_type": "TRUCK_ARRIVING_SECTOR",
                "zone_sector": zone_sector,
            },
        )
        return {
            "status": "success",
            "message": (
                f"Alertas emitidas para vecinos del sector {zone_sector}."
            ),
        }

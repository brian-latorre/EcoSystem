
from typing import List

from sqlalchemy.orm import Session
from sqlalchemy import select

from app.modules.drop_and_go.models import CitizenAlertNotification, DropAndGoRequest
from app.modules.drop_and_go.schemas import DropAndGoBatchCreateInput, DropAndGoCreateInput


class DropAndGoRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(self, payload: DropAndGoCreateInput) -> DropAndGoRequest:
        entity = DropAndGoRequest(
            citizen_id=payload.citizen_id,
            container_code=payload.container_code,
            material_type=payload.material_type.upper(),
            weight_range_declared=payload.weight_range_declared,
            zone_sector=payload.zone_sector,
            status="REGISTRADA"
        )

        self.db.add(entity)
        self.db.commit()
        self.db.refresh(entity)

        return entity

    def create_batch(self, payload: DropAndGoBatchCreateInput) -> List[DropAndGoRequest]:
        entities = [
            DropAndGoRequest(
                citizen_id=payload.citizen_id,
                container_code=payload.container_code,
                material_type=bag.material_type.upper(),
                weight_range_declared=bag.weight_range_declared,
                zone_sector=payload.zone_sector,
                status="REGISTRADA",
            )
            for bag in payload.bags
        ]

        try:
            self.db.add_all(entities)
            self.db.commit()
            for entity in entities:
                self.db.refresh(entity)
        except Exception:
            self.db.rollback()
            raise

        return entities

    def get_by_citizen(self, citizen_id: int) -> List[DropAndGoRequest]:
        stmt = (
            select(DropAndGoRequest)
            .where(DropAndGoRequest.citizen_id == citizen_id)
            .order_by(DropAndGoRequest.created_at.desc())
        )

        return list(self.db.scalars(stmt).all())

    def get_notifications_by_citizen(
        self, citizen_id: int, limit: int = 20
    ) -> List[CitizenAlertNotification]:
        stmt = (
            select(CitizenAlertNotification)
            .where(CitizenAlertNotification.citizen_id == citizen_id)
            .order_by(CitizenAlertNotification.created_at.desc())
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())

import logging
from typing import List, Optional
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.modules.routing.models import RoadBlockage
from app.modules.routing.strategies import GeoNode

logger = logging.getLogger("ecosystem.routing")


class RoutingContainerRepository:
    def __init__(self, db: Session):
        self._db = db

    def get_full_stops_or_fallback(self, fallback_nodes: List[GeoNode]) -> List[GeoNode]:
        try:
            from app.modules.containers.models import Container

            total_containers = self._db.scalar(select(func.count()).select_from(Container)) or 0
            stmt = select(Container).where(Container.status == "LLENO")
            full_containers = list(self._db.scalars(stmt).all())
            if full_containers:
                return [
                    GeoNode(c.id, c.code, c.latitude, c.longitude, c.address)
                    for c in full_containers
                ]
            if total_containers > 0:
                return []
        except Exception as exc:
            logger.warning("Fallo al consultar contenedores llenos en BD: %s", exc)
            self._db.rollback()
        return list(fallback_nodes)

    def list_active_blockages(self) -> List[RoadBlockage]:
        try:
            stmt = (
                select(RoadBlockage)
                .where(RoadBlockage.is_active.is_(True))
                .order_by(RoadBlockage.created_at.desc(), RoadBlockage.id.desc())
            )
            return list(self._db.scalars(stmt).all())
        except Exception as exc:
            logger.warning("Fallo al consultar bloqueos viales en BD: %s", exc)
            self._db.rollback()
            return []

    def create_blockage(
        self, label: str, latitude: float, longitude: float, radius_m: float = 80.0
    ) -> RoadBlockage:
        blockage = RoadBlockage(
            label=label.strip(),
            latitude=latitude,
            longitude=longitude,
            radius_m=radius_m,
            is_active=True,
        )
        self._db.add(blockage)
        self._db.commit()
        self._db.refresh(blockage)
        return blockage

    def deactivate_blockage(self, blockage_id: int) -> Optional[RoadBlockage]:
        blockage = self._db.get(RoadBlockage, blockage_id)
        if blockage is None or not blockage.is_active:
            return None
        blockage.is_active = False
        self._db.commit()
        self._db.refresh(blockage)
        return blockage

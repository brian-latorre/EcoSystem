import logging
from typing import Dict, List
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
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

    def get_container_status_counts(self) -> Dict[str, int]:
        counts = {"total": 0, "disponibles": 0, "llenos": 0, "inactivos": 0}
        try:
            rows = self._db.execute(
                text("SELECT status, COUNT(*) FROM containers GROUP BY status")
            ).all()
            for status_val, cnt in rows:
                count = int(cnt or 0)
                counts["total"] += count
                norm = str(status_val or "").strip().upper()
                if norm == "DISPONIBLE":
                    counts["disponibles"] += count
                elif norm == "LLENO":
                    counts["llenos"] += count
                elif norm == "INACTIVO":
                    counts["inactivos"] += count
        except Exception as exc:
            logger.warning("Fallo al consultar resumen de contenedores en BD: %s", exc)
            self._db.rollback()
        return counts

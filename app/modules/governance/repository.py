import hashlib
from typing import Any, Dict, List
from sqlalchemy import Boolean, Integer, String, func, select, text
from sqlalchemy.orm import Session, Mapped, mapped_column
from app.core.database import Base
from app.modules.governance.models import MaterialPointMultiplier, SystemParameterPolicy
from app.modules.governance.schemas import (
    MultiplierCreateInput,
    ParameterUpdateInput,
    StaffCreateInput,
)

try:
    from app.modules.auth.models import User
    from app.modules.auth.security import hash_password
except ImportError:
    def hash_password(password: str) -> str:
        return hashlib.sha256(password.encode()).hexdigest()

    class User(Base):
        __tablename__ = "users"
        __table_args__ = {"extend_existing": True}
        id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
        full_name: Mapped[str] = mapped_column(String(120), nullable=False)
        email: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
        password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
        role: Mapped[str] = mapped_column(String(30), default="CIUDADANO", nullable=False)
        zone_sector: Mapped[str] = mapped_column(String(80), default="Rímac Centro", nullable=False)
        eco_points_balance: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
        is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


STAFF_ROLES = ["CONDUCTOR", "OPERARIO", "COORDINADOR", "SUPERVISOR"]


class GovernancePolicyRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_parameters(self) -> List[SystemParameterPolicy]:
        return list(self.db.scalars(select(SystemParameterPolicy)).all())

    def list_multipliers(self) -> List[MaterialPointMultiplier]:
        return list(self.db.scalars(select(MaterialPointMultiplier)).all())

    def upsert_parameter(
        self, param_key: str, payload: ParameterUpdateInput
    ) -> SystemParameterPolicy:
        policy = self.db.scalar(
            select(SystemParameterPolicy).where(
                SystemParameterPolicy.param_key == param_key
            )
        )
        if not policy:
            policy = SystemParameterPolicy(
                param_key=param_key,
                param_value=payload.param_value,
                description=payload.description,
            )
            self.db.add(policy)
        else:
            policy.param_value = payload.param_value
            policy.description = payload.description
        self.db.commit()
        self.db.refresh(policy)
        return policy

    def upsert_multiplier(
        self, payload: MultiplierCreateInput
    ) -> MaterialPointMultiplier:
        mat_key = payload.material_type.strip().upper()
        existing = self.db.scalar(
            select(MaterialPointMultiplier).where(
                MaterialPointMultiplier.material_type == mat_key
            )
        )
        if existing:
            existing.points_per_kg = payload.points_per_kg
            existing.co2_saved_per_kg = payload.co2_saved_per_kg
            self.db.commit()
            self.db.refresh(existing)
            return existing
        new_mult = MaterialPointMultiplier(
            material_type=mat_key,
            points_per_kg=payload.points_per_kg,
            co2_saved_per_kg=payload.co2_saved_per_kg,
        )
        self.db.add(new_mult)
        self.db.commit()
        self.db.refresh(new_mult)
        return new_mult


class GovernanceStaffRepository:
    def __init__(self, db: Session):
        self.db = db

    def find_by_email(self, email: str) -> User | None:
        return self.db.scalar(select(User).where(User.email == email))

    def create_staff(self, payload: StaffCreateInput) -> User:
        pwd_hash = hash_password(payload.password)
        user = User(
            full_name=payload.full_name,
            email=payload.email,
            password_hash=pwd_hash,
            role=payload.role.upper(),
            zone_sector=payload.zone_sector,
            is_active=True,
        )
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user

    def list_staff(self) -> List[User]:
        stmt = select(User).where(User.role.in_(STAFF_ROLES)).order_by(User.id.desc())
        return list(self.db.scalars(stmt).all())

    def deactivate_staff(self, user_id: int) -> bool:
        user = self.db.get(User, user_id)
        if not user or user.role not in STAFF_ROLES or not user.is_active:
            return False
        user.is_active = False
        self.db.commit()
        return True

    def activate_staff(self, user_id: int) -> bool:
        user = self.db.get(User, user_id)
        if not user or user.role not in STAFF_ROLES:
            return False
        if not user.is_active:
            user.is_active = True
            self.db.commit()
        return True


class GovernanceAnalyticsRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_plant_metrics(self) -> Dict[str, Any]:
        kg_by_material: Dict[str, float] = {
            "PLASTICO": 0.0,
            "PAPEL": 0.0,
            "VIDRIO": 0.0,
            "METAL": 0.0,
        }
        total_kg = 0.0
        total_co2 = 0.0
        try:
            from app.modules.plant.models import PlantProcessingRecord

            rows = self.db.execute(
                select(
                    PlantProcessingRecord.verified_material,
                    func.coalesce(func.sum(PlantProcessingRecord.verified_weight_kg), 0.0),
                    func.coalesce(func.sum(PlantProcessingRecord.co2_saved_kg), 0.0),
                )
                .where(PlantProcessingRecord.is_contaminated.is_(False))
                .group_by(PlantProcessingRecord.verified_material)
            ).all()

            for material, weight_sum, co2_sum in rows:
                mat_key = str(material or "").strip().upper()
                w = float(weight_sum or 0.0)
                c = float(co2_sum or 0.0)
                total_kg += w
                total_co2 += c
                if mat_key:
                    kg_by_material[mat_key] = round(kg_by_material.get(mat_key, 0.0) + w, 2)
        except Exception:
            self.db.rollback()

        return {
            "total_kg_recycled": round(total_kg, 2),
            "kg_by_material": kg_by_material,
            "total_co2_saved_kg": round(total_co2, 2),
        }

    def get_containers_summary(self) -> Dict[str, int]:
        summary = {"total": 0, "disponibles": 0, "llenos": 0, "inactivos": 0}
        try:
            rows = self.db.execute(
                text("SELECT status, COUNT(*) FROM containers GROUP BY status")
            ).all()
            for status_val, cnt in rows:
                count = int(cnt or 0)
                summary["total"] += count
                norm = str(status_val or "").strip().upper()
                if norm == "DISPONIBLE":
                    summary["disponibles"] += count
                elif norm == "LLENO":
                    summary["llenos"] += count
                elif norm == "INACTIVO":
                    summary["inactivos"] += count
        except Exception:
            self.db.rollback()
        return summary

    def get_packages_summary(self) -> Dict[str, int]:
        summary = {
            "registrados": 0,
            "recolectados": 0,
            "procesados": 0,
            "rechazados": 0,
        }
        try:
            from app.modules.drop_and_go.models import DropAndGoRequest

            rows = self.db.execute(
                select(DropAndGoRequest.status, func.count(DropAndGoRequest.id)).group_by(
                    DropAndGoRequest.status
                )
            ).all()
            for status_val, cnt in rows:
                count = int(cnt or 0)
                norm = str(status_val or "").strip().upper()
                if norm in ("REGISTRADA", "PENDIENTE"):
                    summary["registrados"] += count
                elif norm in ("RECOLECTADA", "RECOLECTADO"):
                    summary["recolectados"] += count
                elif norm in ("PROCESADO_EN_PLANTA", "PROCESADA"):
                    summary["procesados"] += count
                elif norm in ("RECHAZADO", "RECHAZADA", "CONTAMINADO", "CONTAMINADA"):
                    summary["rechazados"] += count
        except Exception:
            self.db.rollback()
        return summary

    def get_rewards_summary(self) -> Dict[str, int]:
        summary = {
            "total_redemptions": 0,
            "total_points_redeemed": 0,
            "active_rewards_count": 0,
        }
        try:
            from app.modules.rewards.models import RewardItem, RewardRedemption

            red_row = self.db.execute(
                select(
                    func.count(RewardRedemption.id),
                    func.coalesce(func.sum(RewardRedemption.points_spent), 0),
                ).where(RewardRedemption.status != "ANULADO")
            ).first()
            if red_row:
                summary["total_redemptions"] = int(red_row[0] or 0)
                summary["total_points_redeemed"] = int(red_row[1] or 0)

            active_count = self.db.scalar(
                select(func.count(RewardItem.id)).where(RewardItem.is_active.is_(True))
            )
            summary["active_rewards_count"] = int(active_count or 0)
        except Exception:
            self.db.rollback()
        return summary

    def get_pending_waste_reports_count(self) -> int:
        try:
            cnt = self.db.scalar(
                text(
                    "SELECT COUNT(*) FROM abandoned_waste_reports WHERE status = 'PENDIENTE'"
                )
            )
            return int(cnt or 0)
        except Exception:
            self.db.rollback()
            return 0

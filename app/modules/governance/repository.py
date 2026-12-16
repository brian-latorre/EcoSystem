import hashlib
from typing import List
from sqlalchemy import Integer, String, Boolean, select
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

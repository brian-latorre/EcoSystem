from typing import Any, Dict, List
from sqlalchemy.orm import Session

from app.modules.governance.models import MaterialPointMultiplier, SystemParameterPolicy
from app.modules.governance.repository import (
    STAFF_ROLES,
    GovernanceAnalyticsRepository,
    GovernancePolicyRepository,
    GovernanceStaffRepository,
)
from app.modules.governance.schemas import (
    MultiplierCreateInput,
    ParameterUpdateInput,
    StaffCreateInput,
)


class InvalidStaffRoleError(Exception):
    pass


class StaffEmailConflictError(Exception):
    pass


class StaffNotFoundError(Exception):
    pass


class GovernanceService:
    def __init__(self, db: Session):
        self._policy_repo = GovernancePolicyRepository(db)
        self._staff_repo = GovernanceStaffRepository(db)
        self._analytics_repo = GovernanceAnalyticsRepository(db)

    def get_dashboard_summary(self) -> Dict[str, Any]:
        plant_metrics = self._analytics_repo.get_plant_metrics()
        return {
            "total_kg_recycled": plant_metrics["total_kg_recycled"],
            "kg_by_material": plant_metrics["kg_by_material"],
            "total_co2_saved_kg": plant_metrics["total_co2_saved_kg"],
            "containers_summary": self._analytics_repo.get_containers_summary(),
            "packages_summary": self._analytics_repo.get_packages_summary(),
            "rewards_summary": self._analytics_repo.get_rewards_summary(),
            "pending_waste_reports_count": self._analytics_repo.get_pending_waste_reports_count(),
        }

    def list_policies(self) -> Dict[str, Any]:
        return {
            "system_parameters": self._policy_repo.list_parameters(),
            "material_multipliers": self._policy_repo.list_multipliers(),
        }

    def update_parameter(
        self, param_key: str, payload: ParameterUpdateInput
    ) -> SystemParameterPolicy:
        return self._policy_repo.upsert_parameter(param_key, payload)

    def upsert_multiplier(
        self, payload: MultiplierCreateInput
    ) -> MaterialPointMultiplier:
        return self._policy_repo.upsert_multiplier(payload)

    def register_staff(self, payload: StaffCreateInput):
        normalized_role = payload.role.strip().upper()
        if normalized_role not in STAFF_ROLES:
            raise InvalidStaffRoleError(
                f"Rol inválido para personal operativo. Permitidos: {', '.join(STAFF_ROLES)}"
            )
        if self._staff_repo.find_by_email(payload.email):
            raise StaffEmailConflictError(
                "El correo electrónico ya se encuentra registrado"
            )
        return self._staff_repo.create_staff(payload)

    def list_staff(self) -> List:
        return self._staff_repo.list_staff()

    def deactivate_staff(self, user_id: int) -> Dict[str, str]:
        if not self._staff_repo.deactivate_staff(user_id):
            raise StaffNotFoundError("Usuario no encontrado")
        return {
            "status": "success",
            "message": f"Usuario {user_id} desactivado correctamente",
        }

    def activate_staff(self, user_id: int) -> Dict[str, str]:
        if not self._staff_repo.activate_staff(user_id):
            raise StaffNotFoundError("Usuario no encontrado")
        return {
            "status": "success",
            "message": f"Usuario {user_id} reactivado correctamente",
        }

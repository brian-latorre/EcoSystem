from typing import Dict
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ParameterUpdateInput(BaseModel):
    param_value: float = Field(..., gt=0)
    description: str = Field(..., min_length=1, max_length=255)


class MultiplierCreateInput(BaseModel):
    material_type: str = Field(..., min_length=1, max_length=40, examples=["PLASTICO"])
    points_per_kg: int = Field(..., gt=0, examples=[5])
    co2_saved_per_kg: float = Field(1.45, ge=0.0, examples=[1.45])


class StaffCreateInput(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=6)
    role: str = Field(..., examples=["CONDUCTOR", "OPERARIO", "COORDINADOR", "SUPERVISOR"])
    zone_sector: str = Field("Rímac Centro", min_length=1, max_length=80)


class StaffMemberResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str
    role: str
    zone_sector: str
    is_active: bool


class ContainersSummary(BaseModel):
    total: int = 0
    disponibles: int = 0
    llenos: int = 0
    inactivos: int = 0


class PackagesSummary(BaseModel):
    registrados: int = 0
    recolectados: int = 0
    procesados: int = 0
    rechazados: int = 0


class RewardsSummary(BaseModel):
    total_redemptions: int = 0
    total_points_redeemed: int = 0
    active_rewards_count: int = 0


class DashboardSummaryResponse(BaseModel):
    total_kg_recycled: float = 0.0
    kg_by_material: Dict[str, float]
    total_co2_saved_kg: float = 0.0
    containers_summary: ContainersSummary
    packages_summary: PackagesSummary
    rewards_summary: RewardsSummary
    pending_waste_reports_count: int = 0

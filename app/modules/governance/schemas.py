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

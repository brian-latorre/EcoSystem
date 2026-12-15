from pydantic import BaseModel, EmailStr, Field, field_validator

from app.modules.auth.models import UserRole


class CitizenRegisterInput(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=128)
    zone_sector: str = Field("Rímac Centro", min_length=1, max_length=80)

    @field_validator("full_name", "zone_sector")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("El campo no puede estar vacío")
        return cleaned


class LoginInput(BaseModel):
    email: EmailStr
    password: str
    expected_role: UserRole


class CitizenRegisterOutput(BaseModel):
    id: int
    full_name: str
    role: UserRole
    sector: str


class LoginOutput(BaseModel):
    user_id: int
    full_name: str
    role: UserRole
    eco_points: int
    zone_sector: str = "Rímac Centro"
    access_token: str = ""
    token_type: str = "bearer"

from datetime import datetime
from typing import List

from pydantic import BaseModel, Field, field_validator


class DropAndGoCreateInput(BaseModel):
    citizen_id: int = Field(..., gt=0)
    container_code: str = Field(..., min_length=1, max_length=30, examples=["CONT-RIMAC-01"])
    material_type: str = Field(..., min_length=1, max_length=40, examples=["PLASTICO"])
    weight_range_declared: str = Field(..., min_length=1, max_length=30, examples=["5-10kg"])
    zone_sector: str = Field("Rímac Centro", min_length=1, max_length=80, examples=["Rímac Centro"])

    @field_validator("container_code", "material_type", "weight_range_declared", "zone_sector")
    @classmethod
    def strip_nonempty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("El campo no puede estar vacío")
        return value


class DropAndGoBagItem(BaseModel):
    material_type: str = Field(..., min_length=1, max_length=40, examples=["PLASTICO"])
    weight_range_declared: str = Field(..., min_length=1, max_length=30, examples=["5-10kg"])

    @field_validator("material_type", "weight_range_declared")
    @classmethod
    def strip_nonempty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("El campo no puede estar vacío")
        return value


class DropAndGoBatchCreateInput(BaseModel):
    citizen_id: int = Field(..., gt=0)
    container_code: str = Field(..., min_length=1, max_length=30, examples=["CONT-RIMAC-01"])
    zone_sector: str = Field("Rímac Centro", min_length=1, max_length=80, examples=["Rímac Centro"])
    bags: List[DropAndGoBagItem] = Field(..., min_length=1, max_length=20)

    @field_validator("container_code", "zone_sector")
    @classmethod
    def strip_nonempty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("El campo no puede estar vacío")
        return value


class DropAndGoResponse(BaseModel):
    id: int
    package_code: str
    citizen_id: int
    container_code: str
    material_type: str
    weight_range_declared: str
    zone_sector: str
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class CitizenNotificationResponse(BaseModel):
    id: int
    citizen_id: int
    title: str
    message: str
    channel: str
    created_at: datetime

    class Config:
        from_attributes = True

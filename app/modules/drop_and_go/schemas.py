from datetime import datetime

from pydantic import BaseModel, Field


class DropAndGoCreateInput(BaseModel):
    citizen_id: int = Field(..., gt=0)
    container_code: str = Field(..., min_length=1, examples=["CONT-RIMAC-01"])
    material_type: str = Field(..., min_length=1, examples=["PLASTICO"])
    weight_range_declared: str = Field(..., min_length=1, examples=["5-10kg"])
    zone_sector: str = Field("Rímac Centro", min_length=1, examples=["Rímac Centro"])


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

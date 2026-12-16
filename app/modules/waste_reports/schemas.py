from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field, field_validator

ALLOWED_PHOTO_PREFIXES = (
    "data:image/jpeg;base64,",
    "data:image/png;base64,",
    "data:image/webp;base64,",
    "/static/",
    "https://",
    "http://",
)
MAX_PHOTO_EVIDENCE_CHARS = 2_000_000


class WasteReportCreate(BaseModel):
    citizen_id: int = Field(
        ..., gt=0
    )
    description: str = Field(
        ..., min_length=1, max_length=250
    )
    photo_evidence_url: str = Field(
        ..., min_length=1, max_length=MAX_PHOTO_EVIDENCE_CHARS
    )
    address_reference: str = Field(
        ..., min_length=1, max_length=200
    )
    latitude: float = Field(
        ..., ge=-90.0, le=90.0
    )
    longitude: float = Field(
        ..., ge=-180.0, le=180.0
    )

    @field_validator("photo_evidence_url")
    @classmethod
    def validate_photo_evidence_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not any(cleaned.startswith(prefix) for prefix in ALLOWED_PHOTO_PREFIXES):
            raise ValueError(
                "Formato de evidencia fotográfica no permitido "
                "(use imagen JPEG/PNG/WebP en base64 o URL válida)"
            )
        return cleaned

class WasteReportStatusUpdate(BaseModel):
    status: Literal["PENDIENTE", "ATENDIDA"]

class WasteReportResponse(BaseModel):
    id: int
    citizen_id: int
    description: str
    photo_evidence_url: str
    address_reference: str
    latitude: float
    longitude: float
    status: str
    created_at: datetime

    model_config = {
        "from_attributes": True
        }
from datetime import datetime
from typing import Dict, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

RoleTested = Literal["CIUDADANO", "CONDUCTOR", "OPERARIO", "ADMIN", "GENERAL"]
FeedbackCategory = Literal["APRECIACION", "BUG", "MEJORA_UX"]


class FeedbackCreateInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    evaluator_name: str = Field(..., min_length=2, max_length=100)
    evaluator_team: Optional[str] = Field(default=None, max_length=80)
    role_tested: RoleTested
    category: FeedbackCategory
    rating: int = Field(..., ge=1, le=5)
    module_affected: str = Field(..., min_length=2, max_length=60)
    description: str = Field(..., min_length=5, max_length=500)

    @field_validator("evaluator_name", "module_affected", "description")
    @classmethod
    def _strip_required(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("El campo no puede estar vacío")
        return cleaned

    @field_validator("evaluator_team")
    @classmethod
    def _strip_optional(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class FeedbackResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    evaluator_name: str
    evaluator_team: Optional[str] = None
    role_tested: str
    category: str
    rating: int
    module_affected: str
    description: str
    status: str
    created_at: datetime


class FeedbackSummaryResponse(BaseModel):
    total_reports: int
    average_rating: float
    by_category: Dict[str, int]
    open_count: int
    resolved_count: int

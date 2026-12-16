from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class UserFeedbackReport(Base):
    __tablename__ = "user_feedback_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    evaluator_name: Mapped[str] = mapped_column(String(100), nullable=False)
    evaluator_team: Mapped[Optional[str]] = mapped_column(
        String(80), nullable=True, default=None
    )
    role_tested: Mapped[str] = mapped_column(String(30), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    module_affected: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="ABIERTA", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False
    )

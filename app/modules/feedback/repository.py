from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.feedback.models import UserFeedbackReport
from app.modules.feedback.schemas import FeedbackCreateInput

CATEGORIES = ("APRECIACION", "BUG", "MEJORA_UX")


class FeedbackRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def create(self, payload: FeedbackCreateInput) -> UserFeedbackReport:
        report = UserFeedbackReport(
            evaluator_name=payload.evaluator_name,
            evaluator_team=payload.evaluator_team,
            role_tested=payload.role_tested,
            category=payload.category,
            rating=payload.rating,
            module_affected=payload.module_affected,
            description=payload.description,
            status="ABIERTA",
        )
        self._db.add(report)
        self._db.commit()
        self._db.refresh(report)
        return report

    def list_all(self) -> List[UserFeedbackReport]:
        stmt = select(UserFeedbackReport).order_by(
            UserFeedbackReport.created_at.desc(),
            UserFeedbackReport.id.desc(),
        )
        return list(self._db.scalars(stmt).all())

    def get_by_id(self, feedback_id: int) -> Optional[UserFeedbackReport]:
        return self._db.get(UserFeedbackReport, feedback_id)

    def get_summary(self) -> Dict[str, Any]:
        total = self._db.scalar(select(func.count(UserFeedbackReport.id))) or 0
        avg_raw = self._db.scalar(select(func.avg(UserFeedbackReport.rating)))
        average_rating = round(float(avg_raw), 2) if avg_raw is not None else 0.0

        by_category: Dict[str, int] = {cat: 0 for cat in CATEGORIES}
        cat_rows = self._db.execute(
            select(UserFeedbackReport.category, func.count(UserFeedbackReport.id)).group_by(
                UserFeedbackReport.category
            )
        ).all()
        for category, count in cat_rows:
            by_category[category] = int(count)

        open_count = (
            self._db.scalar(
                select(func.count(UserFeedbackReport.id)).where(
                    UserFeedbackReport.status == "ABIERTA"
                )
            )
            or 0
        )
        resolved_count = (
            self._db.scalar(
                select(func.count(UserFeedbackReport.id)).where(
                    UserFeedbackReport.status == "RESUELTA"
                )
            )
            or 0
        )

        return {
            "total_reports": int(total),
            "average_rating": average_rating,
            "by_category": by_category,
            "open_count": int(open_count),
            "resolved_count": int(resolved_count),
        }

    def mark_resolved(self, report: UserFeedbackReport) -> UserFeedbackReport:
        report.status = "RESUELTA"
        self._db.commit()
        self._db.refresh(report)
        return report

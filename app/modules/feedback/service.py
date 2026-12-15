from typing import List

from app.modules.feedback.models import UserFeedbackReport
from app.modules.feedback.repository import FeedbackRepository
from app.modules.feedback.schemas import FeedbackCreateInput, FeedbackSummaryResponse


class FeedbackDomainError(Exception):
    pass


class FeedbackNotFoundError(FeedbackDomainError):
    pass


class FeedbackAlreadyResolvedError(FeedbackDomainError):
    pass


class FeedbackService:
    def __init__(self, repo: FeedbackRepository) -> None:
        self._repo = repo

    def submit_feedback(self, payload: FeedbackCreateInput) -> UserFeedbackReport:
        return self._repo.create(payload)

    def list_feedback(self) -> List[UserFeedbackReport]:
        return self._repo.list_all()

    def get_summary(self) -> FeedbackSummaryResponse:
        summary = self._repo.get_summary()
        return FeedbackSummaryResponse(**summary)

    def resolve_feedback(self, feedback_id: int) -> UserFeedbackReport:
        report = self._repo.get_by_id(feedback_id)
        if report is None:
            raise FeedbackNotFoundError(f"Reporte UAT #{feedback_id} no encontrado")
        if report.status == "RESUELTA":
            raise FeedbackAlreadyResolvedError(
                f"El reporte UAT #{feedback_id} ya fue marcado como resuelto"
            )
        return self._repo.mark_resolved(report)

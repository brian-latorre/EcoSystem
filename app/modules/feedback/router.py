from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.auth.dependencies import require_roles
from app.modules.auth.models import UserRole
from app.modules.feedback.repository import FeedbackRepository
from app.modules.feedback.schemas import (
    FeedbackCreateInput,
    FeedbackResponse,
    FeedbackSummaryResponse,
)
from app.modules.feedback.service import (
    FeedbackAlreadyResolvedError,
    FeedbackNotFoundError,
    FeedbackService,
)

router = APIRouter(
    prefix="/feedback",
    tags=["Pruebas de Usuario UAT e Incidencias"],
)

ADMIN_ROLES = (UserRole.ADMIN, UserRole.COORDINADOR, UserRole.SUPERVISOR)


def get_feedback_service(db: Session = Depends(get_db)) -> FeedbackService:
    return FeedbackService(FeedbackRepository(db))


@router.post(
    "",
    response_model=FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_feedback(
    payload: FeedbackCreateInput,
    service: FeedbackService = Depends(get_feedback_service),
):
    return service.submit_feedback(payload)


@router.get(
    "",
    response_model=List[FeedbackResponse],
)
def list_feedback(
    service: FeedbackService = Depends(get_feedback_service),
):
    return service.list_feedback()


@router.get(
    "/summary",
    response_model=FeedbackSummaryResponse,
)
def get_feedback_summary(
    service: FeedbackService = Depends(get_feedback_service),
):
    return service.get_summary()


@router.patch(
    "/{feedback_id}/resolve",
    response_model=FeedbackResponse,
)
def resolve_feedback(
    feedback_id: int,
    service: FeedbackService = Depends(get_feedback_service),
    _: dict = Depends(require_roles(*ADMIN_ROLES)),
):
    try:
        return service.resolve_feedback(feedback_id)
    except FeedbackNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except FeedbackAlreadyResolvedError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

from logging import getLogger

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import CurrentUser, get_current_user, require_sre_admin
from app.api.endpoints.schemas import (
    FeedbackRequest,
    FeedbackResponse,
    MetricsResponse,
)
from app.services.cache import get_metrics, save_feedback

logger = getLogger(__name__)

router = APIRouter(prefix="/api", tags=["metrics"])


@router.post("/feedback", response_model=FeedbackResponse)
def submit_feedback(
    req: FeedbackRequest,
    user: CurrentUser = Depends(get_current_user),
):
    try:
        updated = save_feedback(
            log_id=req.log_id,
            user_id=user.user_id,
            rating=req.rating,
        )
    except ValueError as exc:
        logger.warning("Feedback bad request: %s", exc)
        raise HTTPException(status_code=400, detail=str(exc))

    if not updated:
        raise HTTPException(
            status_code=404,
            detail=f"Audit log entry {req.log_id} not found",
        )

    logger.info(
        "feedback user_id=%s log_id=%d rating=%d",
        user.user_id,
        req.log_id,
        req.rating,
    )
    return FeedbackResponse(ok=True, log_id=req.log_id, rating=req.rating)


@router.get(
    "/metrics",
    response_model=MetricsResponse,
    dependencies=[Depends(require_sre_admin)],
)
def read_metrics():
    return get_metrics()
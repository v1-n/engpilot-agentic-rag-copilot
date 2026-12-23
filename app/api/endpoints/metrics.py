from logging import getLogger

from fastapi import APIRouter, HTTPException

from app.api.endpoints.schemas import (
    FeedbackRequest,
    FeedbackResponse,
    MetricsResponse,
)
from app.services.cache import get_metrics, save_feedback

logger = getLogger(__name__)

router = APIRouter(prefix="/api", tags=["metrics"])

@router.post("/feedback", response_model=FeedbackResponse)
def submit_feedback(req: FeedbackRequest):
    try:
        updated = save_feedback(log_id=req.log_id, rating=req.rating)
    except ValueError as exc:
        logger.warning("Feedback bad request: %s", exc)
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        logger.exception("Failed to save feedback for log_id=%d", req.log_id)
        raise HTTPException(status_code=500, detail="Failed to save feedback")

    if not updated:
        raise HTTPException(
            status_code=404,
            detail=f"Audit log entry {req.log_id} not found",
        )

    logger.info("feedback log_id=%d rating=%d", req.log_id, req.rating)
    return FeedbackResponse(ok=True, log_id=req.log_id, rating=req.rating)

@router.get("/metrics",response_model=MetricsResponse)
def read_metrics():
    return get_metrics()
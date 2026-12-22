from logging import getLogger

from fastapi import APIRouter, HTTPException

from app.api.endpoints.schemas import ChatRequest, ChatResponse
from app.rag.workflow import run_copilot
import time
logger = getLogger(__name__)

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("", response_model=ChatResponse)
def chat(req: ChatRequest):
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty")

    t0 = time.perf_counter()

    try:
        result = run_copilot(
            question=question,
            role=req.role,
            filters=req.filters,
        )
    except ValueError as exc:
        logger.warning("Chat bad request: %s", exc)
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        logger.exception("Copilot failed to process request")
        raise HTTPException(status_code=500, detail="Copilot failed to process request")

    latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    logger.info(
        "chat role=%s route=%s source=%s retries=%d latency_ms=%.2f",
        result["role"],
        result["route"],
        result["source_type"],
        result["retry_count"],
        latency_ms,
    )
    return ChatResponse(
        question=result["question"],
        answer=result["answer"],
        role=result["role"],
        source_type=result["source_type"],
        citations=result["citations"],
        route=result["route"],
        retry_count=result["retry_count"],
        trace=result["trace"],
        latency_ms=latency_ms,
    )
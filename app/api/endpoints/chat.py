from logging import getLogger
import time

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import CurrentUser, get_current_user
from app.api.endpoints.schemas import ChatRequest, ChatResponse
from app.rag.workflow import run_copilot
from app.services.cache import (
    get_cached_response,
    log_request,
    set_cached_response,
)

logger = getLogger(__name__)

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(
    req: ChatRequest,
    user: CurrentUser = Depends(get_current_user),
):
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty")

    t0 = time.perf_counter()

    # 1. Check SQLite query_cache first (partitioned by JWT role)
    cached = get_cached_response(
        question=question,
        role=user.role,
        filters=req.filters,
    )

    if cached is not None:
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        log_id = log_request(
            question=question,
            user_id=user.user_id,
            role=user.role,
            route=cached["route"],
            source_type=cached["source_type"],
            cache_hit=True,
            retry_count=cached["retry_count"],
            latency_ms=latency_ms,
            citations=cached["citations"],
            trace=cached["trace"],
        )
        logger.info(
            "chat user_id=%s role=%s route=%s source=%s cache_hit=True latency_ms=%.2f",
            user.user_id,
            user.role,
            cached["route"],
            cached["source_type"],
            latency_ms,
        )
        return ChatResponse(
            log_id=log_id,
            question=question,
            answer=cached["answer"],
            role=user.role,
            source_type=cached["source_type"],
            citations=cached["citations"],
            route=cached["route"],
            retry_count=cached["retry_count"],
            trace=cached["trace"],
            latency_ms=latency_ms,
            cache_hit=True,
        )

    # 2. Cache MISS -> run full LangGraph RAG pipeline
    try:
        result = run_copilot(
            question=question,
            role=user.role,
            filters=req.filters,
        )
    except ValueError as exc:
        logger.warning("Chat bad request: %s", exc)
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        logger.exception("Copilot failed to process request")
        raise HTTPException(status_code=500, detail="Copilot failed to process request")

    set_cached_response(
        question=question,
        role=user.role,
        filters=req.filters,
        response_data=result,
    )
    latency_ms = round((time.perf_counter() - t0) * 1000, 2)

    log_id = log_request(
        question=question,
        user_id=user.user_id,
        role=result["role"],
        route=result["route"],
        source_type=result["source_type"],
        cache_hit=False,
        retry_count=result["retry_count"],
        latency_ms=latency_ms,
        citations=result["citations"],
        trace=result["trace"],
    )

    logger.info(
        "chat user_id=%s role=%s route=%s source=%s cache_hit=False retries=%d latency_ms=%.2f",
        user.user_id,
        result["role"],
        result["route"],
        result["source_type"],
        result["retry_count"],
        latency_ms,
    )
    return ChatResponse(
        log_id=log_id,
        question=result["question"],
        answer=result["answer"],
        role=result["role"],
        source_type=result["source_type"],
        citations=result["citations"],
        route=result["route"],
        retry_count=result["retry_count"],
        trace=result["trace"],
        latency_ms=latency_ms,
        cache_hit=False,
    )
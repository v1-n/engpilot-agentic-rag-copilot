from logging import getLogger

from fastapi import APIRouter, HTTPException

from app.api.endpoints.schemas import ChatRequest, ChatResponse
from app.rag.workflow import run_copilot
import time

from app.services.cache import (
    get_cached_response,
    log_request,
    set_cached_response,
)

logger = getLogger(__name__)

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty")

    t0 = time.perf_counter()

    # 1. Check SQLite query_cache first
    cached = get_cached_response(
        question=question,
        role=req.role,
        filters=req.filters,
    )

    if cached is not None:
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        log_id = log_request(
            question=question,
            role=req.role,
            route=cached["route"],
            source_type=cached["source_type"],
            cache_hit=True,
            retry_count=cached["retry_count"],
            latency_ms=latency_ms,
            citations=cached["citations"],
            trace=cached["trace"],
        )
        logger.info(
            "chat role=%s route=%s source=%s cache_hit=True latency_ms=%.2f",
            req.role,
            cached["route"],
            cached["source_type"],
            latency_ms,
        )
        return ChatResponse(
            log_id=log_id,
            question=question,
            answer=cached["answer"],
            role=req.role,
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
            role=req.role,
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
        role=req.role,
        filters=req.filters,
        response_data=result,
    )
    latency_ms = round((time.perf_counter() - t0) * 1000, 2)

    log_id = log_request(
        question=question,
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
        "chat role=%s route=%s source=%s cache_hit=False retries=%d latency_ms=%.2f",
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
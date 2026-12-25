from typing import Literal
from pydantic import BaseModel, Field, field_validator

ALLOWED_FILTER_KEYS = {"service", "doc_type"}


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    filters: dict[str, str] | None = None

    @field_validator("filters")
    @classmethod
    def validate_filters(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        if value is None:
            return None
        unknown = set(value.keys()) - ALLOWED_FILTER_KEYS
        if unknown:
            raise ValueError(
                f"Unsupported filter key(s): {sorted(unknown)}. Allowed: {sorted(ALLOWED_FILTER_KEYS)}"
            )
        cleaned = {k: v.strip() for k, v in value.items() if isinstance(v, str) and v.strip()}
        return cleaned or None

class ChatResponse(BaseModel):
    log_id: int
    question: str
    answer: str
    source_type: str
    role: str
    citations: list[str]
    retry_count: int
    trace: list[dict]
    latency_ms: float
    route :str
    cache_hit: bool = False

class FeedbackRequest(BaseModel):
    log_id: int = Field(..., ge=1)
    rating: Literal[1, -1]


class FeedbackResponse(BaseModel):
    ok: bool
    log_id: int
    rating: int

class MetricsResponse(BaseModel):
    total_requests: int
    cache_hits: int
    cache_hit_rate_pct: float
    avg_latency_ms: float
    counts_by_source: dict[str, int]
    thumbs_up: int
    thumbs_down: int

class IngestResponse(BaseModel):
    ok: bool
    uploaded_files: list[str]
    total_chunks: int
    cleared_cache_rows: int
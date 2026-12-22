from pydantic import BaseModel,Field
from typing import Literal

class ChatRequest(BaseModel):
    question: str=Field(..., min_length=1, max_length=2000)
    role: Literal["developer", "sre_admin"] = "developer"
    filters: dict | None = None

class ChatResponse(BaseModel):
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
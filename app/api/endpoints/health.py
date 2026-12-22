from fastapi import APIRouter
from app.rag.retriever import get_collection

import logging
logger = logging.getLogger("EngPilot.health")
router = APIRouter()

@router.get("/health")
def check_health():
    try:
        chunk_count = get_collection().count()
        return {
            "status": "ok",
            "msg": "EngPilot AI service is running",
            "vector_db": "connected",
            "indexed_chunks": chunk_count,
        }
    except Exception as exc:
        logger.warning("Health check: ChromaDB unavailable (%s)", exc)
        return {
            "status": "degraded",
            "msg": "EngPilot AI service is running, but vector DB is unavailable",
            "vector_db": "unavailable",
            "indexed_chunks": 0,
        }


from contextlib import asynccontextmanager
from logging import getLogger
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.api.router import api_router
from app.rag.retriever import get_collection
from app.services.cache import init_db

logger = getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Initialize & safely migrate SQLite tables (query_cache, audit_logs)
    init_db()
    logger.info("SQLite database initialized.")

    # 2. Warm up vector store / retriever index so the first request isn't cold
    try:
        chunk_count = get_collection().count()
        logger.info("ChromaDB warmed up (%d chunks loaded).", chunk_count)
    except Exception:
        logger.exception("ChromaDB warm-up failed on startup.")

    yield

    logger.info("EngPilot shutting down cleanly.")


app = FastAPI(
    title="EngPilot",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)

FRONTEND_INDEX = Path(__file__).resolve().parents[1] / "frontend" / "index.html"


@app.get("/", include_in_schema=False)
def serve_frontend():
    return FileResponse(FRONTEND_INDEX)
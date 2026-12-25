import hmac
import os
import threading
from logging import getLogger
from pathlib import Path

from fastapi import APIRouter, File, Header, HTTPException, UploadFile

from app.api.endpoints.schemas import IngestResponse
from app.rag.ingestion import ingest_documents
from app.rag.retriever import clear_retriever_cache, get_collection
from app.services.cache import clear_query_cache

logger = getLogger(__name__)

router = APIRouter(prefix="/api", tags=["ingest"])

BASE_DIR = Path(__file__).resolve().parents[3]
DATA_DIR = BASE_DIR / "data"
ALLOWED_EXTENSIONS = {".md", ".pdf"}
MAX_BYTES = 10 * 1024 * 1024  # 10 MB
_ingest_lock = threading.Lock()


def _verify_admin_key(x_admin_key: str | None) -> None:
    expected = os.getenv("ADMIN_INGEST_KEY", "").strip()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="Admin ingest key is not configured",
        )
    if not x_admin_key or not hmac.compare_digest(x_admin_key, expected):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing X-Admin-Key",
        )


def _save_upload(upload: UploadFile) -> str:
    safe_name = Path(upload.filename or "").name.strip()
    if not safe_name:
        raise HTTPException(status_code=400, detail="Uploaded filename cannot be empty")

    if Path(safe_name).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type for '{safe_name}'. Only .md and .pdf are allowed.",
        )

    data = upload.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds 10 MB limit")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    target_path = DATA_DIR / safe_name
    target_path.write_bytes(data)
    return safe_name


@router.post("/ingest", response_model=IngestResponse)
def ingest(
    files: list[UploadFile] = File(default=[]),
    x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
):
    # 1. Fail-closed constant-time admin key check
    _verify_admin_key(x_admin_key)

    # 2. Prevent concurrent ingest runs from racing on files, ChromaDB, or caches
    if not _ingest_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Ingestion already in progress")

    try:
        # 3. Validate & save any uploaded .md / .pdf files
        uploaded_files: list[str] = []
        for upload in files:
            if not upload.filename:
                continue
            uploaded_files.append(_save_upload(upload))

        # 4. Re-index KB and clear both in-memory & SQLite caches
        try:
            ingest_documents()
            clear_retriever_cache()
            cleared_cache_rows = clear_query_cache()
            total_chunks = get_collection().count()
        except Exception:
            logger.exception("Ingestion pipeline failed")
            raise HTTPException(status_code=500, detail="Ingestion pipeline failed")
    finally:
        _ingest_lock.release()

    logger.info(
        "ingest uploaded=%d total_chunks=%d cleared_cache_rows=%d",
        len(uploaded_files),
        total_chunks,
        cleared_cache_rows,
    )
    return IngestResponse(
        ok=True,
        uploaded_files=uploaded_files,
        total_chunks=total_chunks,
        cleared_cache_rows=cleared_cache_rows,
    )
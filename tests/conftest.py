import pytest

from app.rag.ingestion import DATA_DIR, ingest_documents
from app.rag.retriever import clear_retriever_cache, get_collection


@pytest.fixture(scope="session", autouse=True)
def ensure_vector_store():
    """Build ChromaDB vector_store automatically on a fresh clone if missing/empty."""
    vector_store_dir = DATA_DIR / "vector_store"
    needs_ingest = not vector_store_dir.exists()

    if not needs_ingest:
        try:
            needs_ingest = get_collection().count() == 0
        except Exception:
            needs_ingest = True

    if needs_ingest:
        ingest_documents()
        clear_retriever_cache()

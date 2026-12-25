import time
from types import SimpleNamespace
import jwt
from fastapi.testclient import TestClient

from app.api.endpoints import chat as chat_endpoint
from app.api.endpoints import health as health_endpoint
from app.api.endpoints import ingest as ingest_endpoint
from app.main import app
from app.services import cache

TEST_JWT_SECRET = "test-only-jwt-secret-key-at-least-32b"


def _make_token(user_id: str = "dev-1", role: str = "developer", exp_offset: int = 3600) -> str:
    payload = {"sub": user_id, "role": role, "exp": int(time.time()) + exp_offset}
    return jwt.encode(payload, TEST_JWT_SECRET, algorithm="HS256")


def _setup_temp_db(monkeypatch, tmp_path):
    db_file = tmp_path / "test_engpilot.db"
    monkeypatch.setattr(cache, "DB_PATH", db_file)
    cache.init_db()
    return db_file


def test_health_connected_and_degraded(monkeypatch):
    monkeypatch.setattr(
        health_endpoint,
        "get_collection",
        lambda: SimpleNamespace(count=lambda: 61),
    )
    client = TestClient(app)
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"
    assert res.json()["indexed_chunks"] == 61

    def _boom():
        raise RuntimeError("Chroma down")

    monkeypatch.setattr(health_endpoint, "get_collection", _boom)
    res_deg = client.get("/health")
    assert res_deg.status_code == 200
    assert res_deg.json()["status"] == "degraded"
    assert res_deg.json()["indexed_chunks"] == 0


def test_auth_required_role_taken_from_jwt_and_filters_whitelisted(monkeypatch, tmp_path):
    _setup_temp_db(monkeypatch, tmp_path)
    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)

    calls = []

    def fake_run_copilot(question: str, role: str = "developer", filters=None):
        calls.append((question, role, filters))
        return {
            "question": question,
            "answer": f"Grounded answer for {role}",
            "role": role,
            "source_type": "private_kb",
            "citations": ["[01_hikari.md § S3]"],
            "route": "engineering_kb",
            "retry_count": 0,
            "trace": [{"node": "route"}, {"node": "generate"}],
        }

    monkeypatch.setattr(chat_endpoint, "run_copilot", fake_run_copilot)
    client = TestClient(app)

    dev_headers = {"Authorization": f"Bearer {_make_token('dev-1', 'developer')}"}
    sre_headers = {"Authorization": f"Bearer {_make_token('sre-1', 'sre_admin')}"}

    # 1. Missing/invalid/expired JWT -> 401
    assert client.post("/api/chat", json={"question": "hi"}).status_code == 401
    assert client.post("/api/chat", json={"question": "hi"}, headers={"Authorization": "Bearer bad"}).status_code == 401
    expired = _make_token("dev-1", "developer", exp_offset=-10)
    assert client.post("/api/chat", json={"question": "hi"}, headers={"Authorization": f"Bearer {expired}"}).status_code == 401
    assert client.post("/api/feedback", json={"log_id": 1, "rating": 1}).status_code == 401
    assert client.get("/api/metrics").status_code == 401

    # 2. Client attempting to pass role="sre_admin" in body is ignored — JWT developer role wins!
    r_forged = client.post(
        "/api/chat",
        headers=dev_headers,
        json={"question": "HikariPool-1 timeout?", "role": "sre_admin"},
    )
    assert r_forged.status_code == 200
    assert r_forged.json()["role"] == "developer"
    assert calls[-1][1] == "developer"

    # 3. Disallowed filter keys rejected (422), allowed keys accepted
    bad_filter = client.post(
        "/api/chat",
        headers=dev_headers,
        json={"question": "test", "filters": {"role_sre_admin": "true"}},
    )
    assert bad_filter.status_code == 422

    ok_filter = client.post(
        "/api/chat",
        headers=dev_headers,
        json={"question": "Filtered query", "filters": {"service": "spring-boot"}},
    )
    assert ok_filter.status_code == 200
    assert calls[-1][2] == {"service": "spring-boot"}

    # 4. Metrics is sre_admin-only -> 403 for developer, 200 for sre_admin
    assert client.get("/api/metrics", headers=dev_headers).status_code == 403
    assert client.get("/api/metrics", headers=sre_headers).status_code == 200


def test_cache_only_private_kb_cross_role_and_feedback_ownership(monkeypatch, tmp_path):
    _setup_temp_db(monkeypatch, tmp_path)
    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)

    calls = []

    def fake_run_copilot(question: str, role: str = "developer", filters=None):
        calls.append((question, role))
        source_type = "external_web" if "outage" in question else "private_kb"
        return {
            "question": question,
            "answer": f"Answer ({source_type}) for {role}",
            "role": role,
            "source_type": source_type,
            "citations": ["[01_hikari.md § S3]"] if source_type == "private_kb" else ["https://status.render.com"],
            "route": "engineering_kb",
            "retry_count": 0,
            "trace": [{"node": "route"}, {"node": "generate"}],
        }

    monkeypatch.setattr(chat_endpoint, "run_copilot", fake_run_copilot)
    client = TestClient(app)

    dev1 = {"Authorization": f"Bearer {_make_token('dev-1', 'developer')}"}
    dev2 = {"Authorization": f"Bearer {_make_token('dev-2', 'developer')}"}
    sre1 = {"Authorization": f"Bearer {_make_token('sre-1', 'sre_admin')}"}

    # 1. private_kb caches and isolates by role
    r1 = client.post("/api/chat", headers=dev1, json={"question": "HikariPool-1 timeout?"})
    r2 = client.post("/api/chat", headers=dev2, json={"question": "  hikaripool-1 timeout? "})
    r3 = client.post("/api/chat", headers=sre1, json={"question": "HikariPool-1 timeout?"})
    assert r1.json()["cache_hit"] is False
    assert r2.json()["cache_hit"] is True
    assert r3.json()["cache_hit"] is False
    assert len(calls) == 2

    # 2. external_web is NOT cached
    w1 = client.post("/api/chat", headers=dev1, json={"question": "Is Render outage happening?"})
    w2 = client.post("/api/chat", headers=dev1, json={"question": "Is Render outage happening?"})
    assert w1.json()["cache_hit"] is False
    assert w2.json()["cache_hit"] is False
    assert len(calls) == 4

    # 3. Feedback ownership: dev-2 cannot rate dev-1's log_id, dev-1 can
    dev1_log_id = r1.json()["log_id"]
    assert client.post("/api/feedback", headers=dev2, json={"log_id": dev1_log_id, "rating": -1}).status_code == 404
    assert client.post("/api/feedback", headers=dev1, json={"log_id": dev1_log_id, "rating": 1}).status_code == 200

    # 4. Metrics checks totals as sre_admin
    metrics = client.get("/api/metrics", headers=sre1).json()
    assert metrics["total_requests"] == 5
    assert metrics["cache_hits"] == 1
    assert metrics["thumbs_up"] == 1
    assert metrics["thumbs_down"] == 0


def test_ingest_auth_validation_and_cache_clear(monkeypatch, tmp_path):
    _setup_temp_db(monkeypatch, tmp_path)
    temp_data_dir = tmp_path / "data"
    monkeypatch.setattr(ingest_endpoint, "DATA_DIR", temp_data_dir)

    client = TestClient(app)

    monkeypatch.delenv("ADMIN_INGEST_KEY", raising=False)
    assert client.post("/api/ingest", headers={"X-Admin-Key": "secret"}).status_code == 503

    monkeypatch.setenv("ADMIN_INGEST_KEY", "super-secret")
    assert client.post("/api/ingest").status_code == 401
    assert client.post("/api/ingest", headers={"X-Admin-Key": "wrong"}).status_code == 401

    bad_ext = client.post(
        "/api/ingest",
        headers={"X-Admin-Key": "super-secret"},
        files={"files": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_ext.status_code == 400

    monkeypatch.setattr(ingest_endpoint, "MAX_BYTES", 5)
    too_big = client.post(
        "/api/ingest",
        headers={"X-Admin-Key": "super-secret"},
        files={"files": ("big.md", b"123456", "text/markdown")},
    )
    assert too_big.status_code == 413
    monkeypatch.setattr(ingest_endpoint, "MAX_BYTES", 10 * 1024 * 1024)

    cache.set_cached_response(
        "test q",
        "developer",
        None,
        {"answer": "a", "source_type": "private_kb", "citations": [], "route": "engineering_kb", "retry_count": 0, "trace": []},
    )
    flags = {"ingested": False, "cleared_retriever": False}
    monkeypatch.setattr(ingest_endpoint, "ingest_documents", lambda: flags.__setitem__("ingested", True))
    monkeypatch.setattr(ingest_endpoint, "clear_retriever_cache", lambda: flags.__setitem__("cleared_retriever", True))
    monkeypatch.setattr(ingest_endpoint, "get_collection", lambda: SimpleNamespace(count=lambda: 62))

    ok = client.post(
        "/api/ingest",
        headers={"X-Admin-Key": "super-secret"},
        files={"files": ("../../evil_runbook.md", b"# Runbook\nFix it", "text/markdown")},
    )
    assert ok.status_code == 200
    assert ok.json() == {
        "ok": True,
        "uploaded_files": ["evil_runbook.md"],
        "total_chunks": 62,
        "cleared_cache_rows": 1,
    }
    assert (temp_data_dir / "evil_runbook.md").exists()
    assert flags == {"ingested": True, "cleared_retriever": True}
    assert cache.get_cached_response("test q", "developer", None) is None


def test_ingest_lock_returns_409_and_releases_on_error(monkeypatch, tmp_path):
    _setup_temp_db(monkeypatch, tmp_path)
    monkeypatch.setenv("ADMIN_INGEST_KEY", "super-secret")
    client = TestClient(app)

    # 1. Simulate another ingest holding the lock -> 409 Conflict
    assert ingest_endpoint._ingest_lock.acquire(blocking=False)
    try:
        conflict = client.post(
            "/api/ingest",
            headers={"X-Admin-Key": "super-secret"},
        )
        assert conflict.status_code == 409
        assert "already in progress" in conflict.json()["detail"].lower()
    finally:
        ingest_endpoint._ingest_lock.release()

    # 2. If ingest_documents raises (500), lock must still be released for subsequent calls
    def _boom():
        raise RuntimeError("disk full")

    monkeypatch.setattr(ingest_endpoint, "ingest_documents", _boom)
    failed = client.post("/api/ingest", headers={"X-Admin-Key": "super-secret"})
    assert failed.status_code == 500

    monkeypatch.setattr(ingest_endpoint, "ingest_documents", lambda: None)
    monkeypatch.setattr(ingest_endpoint, "clear_retriever_cache", lambda: None)
    monkeypatch.setattr(ingest_endpoint, "get_collection", lambda: SimpleNamespace(count=lambda: 61))
    recovered = client.post("/api/ingest", headers={"X-Admin-Key": "super-secret"})
    assert recovered.status_code == 200


def test_store_in_chromadb_deletes_stale_chunks_on_reingest(monkeypatch, tmp_path):
    import chromadb
    import numpy as np
    from langchain_core.documents import Document
    from app.rag import ingestion

    temp_data = tmp_path / "data"
    temp_data.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(ingestion, "DATA_DIR", temp_data)

    v1_chunks = [
        Document(
            page_content="Chunk 1 content",
            metadata={"chunk_id": "doc_sec_001", "source_file": "doc.md", "allowed_roles": ["developer"]},
        ),
        Document(
            page_content="Chunk 2 content (will become stale)",
            metadata={"chunk_id": "doc_sec_002", "source_file": "doc.md", "allowed_roles": ["developer"]},
        ),
    ]
    ingestion.store_in_chromadb(v1_chunks, np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]))

    # Re-ingest shortened file with only 1 chunk
    v2_chunks = [
        Document(
            page_content="Updated chunk 1 content",
            metadata={"chunk_id": "doc_sec_001", "source_file": "doc.md", "allowed_roles": ["developer"]},
        ),
    ]
    ingestion.store_in_chromadb(v2_chunks, np.array([[1.0, 0.0, 0.0]]))

    client = chromadb.PersistentClient(path=str(temp_data / "vector_store"))
    col = client.get_collection(ingestion.COLLECTION_NAME)
    stored = col.get()
    assert stored["ids"] == ["doc_sec_001"]
    assert stored["documents"] == ["Updated chunk 1 content"]


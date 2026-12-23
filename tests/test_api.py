from types import SimpleNamespace
from fastapi.testclient import TestClient

from app.api.endpoints import chat as chat_endpoint
from app.api.endpoints import health as health_endpoint
from app.api.endpoints import ingest as ingest_endpoint
from app.main import app
from app.services import cache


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


def test_chat_cache_hit_cross_role_isolation_feedback_and_metrics(monkeypatch, tmp_path):
    _setup_temp_db(monkeypatch, tmp_path)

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

    # 1. Blank query rejected (400) and invalid role rejected (422)
    assert client.post("/api/chat", json={"question": "   "}).status_code == 400
    assert client.post("/api/chat", json={"question": "hi", "role": "hacker"}).status_code == 422

    # 2. First call -> cache miss
    r1 = client.post("/api/chat", json={"question": "HikariPool-1 timeout?", "role": "developer"})
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["cache_hit"] is False
    assert d1["log_id"] >= 1
    assert len(calls) == 1

    # 3. Same question + same role (even different case/spaces) -> cache hit!
    r2 = client.post("/api/chat", json={"question": "  hikaripool-1 timeout? ", "role": "developer"})
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["cache_hit"] is True
    assert d2["answer"] == d1["answer"]
    assert len(calls) == 1  # run_copilot NOT called again

    # 4. Same question + DIFFERENT role -> must NOT hit developer's cache
    r3 = client.post("/api/chat", json={"question": "HikariPool-1 timeout?", "role": "sre_admin"})
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["cache_hit"] is False
    assert d3["answer"] == "Grounded answer for sre_admin"
    assert len(calls) == 2

    # 5. Feedback on valid + missing log_id
    fb_ok = client.post("/api/feedback", json={"log_id": d1["log_id"], "rating": 1})
    assert fb_ok.status_code == 200
    assert fb_ok.json() == {"ok": True, "log_id": d1["log_id"], "rating": 1}

    fb_missing = client.post("/api/feedback", json={"log_id": 99999, "rating": -1})
    assert fb_missing.status_code == 404

    # 6. Metrics reflect hits, total requests, and feedback
    m = client.get("/api/metrics")
    assert m.status_code == 200
    metrics = m.json()
    assert metrics["total_requests"] == 3
    assert metrics["cache_hits"] == 1
    assert metrics["thumbs_up"] == 1
    assert metrics["thumbs_down"] == 0
    assert metrics["counts_by_source"] == {"private_kb": 3}


def test_ingest_auth_validation_and_cache_clear(monkeypatch, tmp_path):
    _setup_temp_db(monkeypatch, tmp_path)
    temp_data_dir = tmp_path / "data"
    monkeypatch.setattr(ingest_endpoint, "DATA_DIR", temp_data_dir)

    client = TestClient(app)

    # 1. Missing ADMIN_INGEST_KEY in env -> 503
    monkeypatch.delenv("ADMIN_INGEST_KEY", raising=False)
    assert client.post("/api/ingest", headers={"X-Admin-Key": "secret"}).status_code == 503

    # 2. Wrong or missing header -> 401
    monkeypatch.setenv("ADMIN_INGEST_KEY", "super-secret")
    assert client.post("/api/ingest").status_code == 401
    assert client.post("/api/ingest", headers={"X-Admin-Key": "wrong"}).status_code == 401

    # 3. Disallowed file extension -> 400
    bad_ext = client.post(
        "/api/ingest",
        headers={"X-Admin-Key": "super-secret"},
        files={"files": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_ext.status_code == 400

    # 4. File exceeding MAX_BYTES -> 413
    monkeypatch.setattr(ingest_endpoint, "MAX_BYTES", 5)
    too_big = client.post(
        "/api/ingest",
        headers={"X-Admin-Key": "super-secret"},
        files={"files": ("big.md", b"123456", "text/markdown")},
    )
    assert too_big.status_code == 413
    monkeypatch.setattr(ingest_endpoint, "MAX_BYTES", 10 * 1024 * 1024)

    # 5. Valid upload sanitizes path traversal and clears both caches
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
    body = ok.json()
    assert body == {
        "ok": True,
        "uploaded_files": ["evil_runbook.md"],
        "total_chunks": 62,
        "cleared_cache_rows": 1,
    }
    assert (temp_data_dir / "evil_runbook.md").exists()
    assert flags == {"ingested": True, "cleared_retriever": True}
    assert cache.get_cached_response("test q", "developer", None) is None

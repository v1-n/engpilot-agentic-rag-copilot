import sqlite3
from contextlib import closing
from pathlib import Path
import hashlib
import json
import time
from typing import Any
from datetime import datetime, timezone

BASE_DIR = Path(__file__).resolve().parents[2]
DB_PATH = BASE_DIR / "app" / "db" / "engpilot.db"


def _get_conn()->sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn

def init_db()->None:
    with closing(_get_conn()) as conn, conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS query_cache (
                cache_key TEXT PRIMARY KEY,
                response_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at REAL NOT NULL
            ) STRICT;
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                user_id TEXT NOT NULL DEFAULT '',
                question TEXT NOT NULL,
                role TEXT NOT NULL,
                route TEXT NOT NULL,
                source_type TEXT NOT NULL,
                cache_hit INTEGER NOT NULL,
                retry_count INTEGER NOT NULL,
                latency_ms REAL NOT NULL,
                citations_json TEXT NOT NULL,
                trace_json TEXT NOT NULL,
                feedback INTEGER
            ) STRICT;
            """
        )
        # Safe migration for existing engpilot.db files
        cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(audit_logs)").fetchall()
        }
        if "user_id" not in cols:
            conn.execute(
                "ALTER TABLE audit_logs ADD COLUMN user_id TEXT NOT NULL DEFAULT '';"
            )
        conn.commit()

def make_cache_key(question:str,role:str,filters:dict|None)->str:
    norm_q = question.strip().lower()
    norm_filters = json.dumps(filters or {}, sort_keys=True)
    raw = f"{role}|{norm_q}|{norm_filters}"
    return hashlib.sha256(raw.encode()).hexdigest()

def get_cached_response(question: str, role: str, filters: dict | None) -> dict | None:
    cache_key = make_cache_key(question, role, filters)
    now_epoch  = time.time()
    with closing(_get_conn()) as conn:
        row = conn.execute(
            """
            SELECT response_json
            FROM query_cache
            WHERE cache_key = ? AND expires_at > ?
            """,
            (cache_key, now_epoch),
        ).fetchone()

    if row is None:
        return None

    return json.loads(row["response_json"])

def set_cached_response(
        question: str,
        role: str,
        filters: dict | None,
        response_data: dict,
        ttl_seconds: int = 3600
) -> None:
    CACHEABLE = {"private_kb"}
    if response_data.get("source_type") not in CACHEABLE:
        return

    cache_key = make_cache_key(question, role, filters)
    now_iso = datetime.now(timezone.utc).isoformat()
    expires_at = time.time() + ttl_seconds

    cacheable = {
        "answer": response_data["answer"],
        "source_type": response_data["source_type"],
        "citations": response_data["citations"],
        "route": response_data["route"],
        "retry_count": response_data["retry_count"],
        "trace": response_data["trace"],
    }

    with closing(_get_conn()) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO query_cache (
                cache_key,
                response_json,
                created_at,
                expires_at
            )
            VALUES (?, ?, ?, ?)
            """,
            (cache_key, json.dumps(cacheable), now_iso, expires_at),
        )
        conn.commit()

def clear_query_cache() -> int:
    with closing(_get_conn()) as conn, conn:
        cur = conn.execute("DELETE FROM query_cache")
        return cur.rowcount

def log_request(
    question: str,
    role: str,
    route: str,
    source_type: str,
    cache_hit: bool,
    retry_count: int,
    latency_ms: float,
    citations: list[str],
    trace: list[dict[str, Any]],
    user_id: str = "",
) -> int:
    now_iso = datetime.now(timezone.utc).isoformat()
    with closing(_get_conn()) as conn:
        cur = conn.execute(
            """
            INSERT INTO audit_logs (
                created_at,
                user_id,
                question,
                role,
                route,
                source_type,
                cache_hit,
                retry_count,
                latency_ms,
                citations_json,
                trace_json,
                feedback
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
            """,
            (
                now_iso,
                user_id,
                question,
                role,
                route,
                source_type,
                1 if cache_hit else 0,
                retry_count,
                latency_ms,
                json.dumps(citations),
                json.dumps(trace),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def save_feedback(log_id: int, user_id: str, rating: int) -> bool:
    """Record thumbs up (1) or thumbs down (-1) feedback only for the owning user."""
    if rating not in (1, -1):
        raise ValueError(
            f"Invalid rating {rating!r}. Must be 1 (thumbs up) or -1 (thumbs down)."
        )

    with closing(_get_conn()) as conn:
        cur = conn.execute(
            """
            UPDATE audit_logs
            SET feedback = ?
            WHERE id = ? AND user_id = ?
            """,
            (rating, log_id, user_id),
        )
        conn.commit()
        return cur.rowcount > 0

def get_metrics() -> dict[str, Any]:
    with closing(_get_conn()) as conn:
        summary = conn.execute(
            """
            SELECT
                COUNT(*) AS total_requests,
                SUM(CASE WHEN cache_hit = 1 THEN 1 ELSE 0 END) AS cache_hits,
                AVG(latency_ms) AS avg_latency_ms,
                SUM(CASE WHEN feedback = 1 THEN 1 ELSE 0 END) AS thumbs_up,
                SUM(CASE WHEN feedback = -1 THEN 1 ELSE 0 END) AS thumbs_down
            FROM audit_logs
            """
        ).fetchone()

        source_rows = conn.execute(
            """
            SELECT source_type, COUNT(*) AS cnt
            FROM audit_logs
            GROUP BY source_type
            """
        ).fetchall()

    total_requests = summary["total_requests"] or 0
    cache_hits = summary["cache_hits"] or 0
    cache_hit_rate_pct = (
        round((cache_hits / total_requests) * 100, 2) if total_requests > 0 else 0.0
    )
    avg_latency_ms = (
        round(summary["avg_latency_ms"], 2)
        if summary["avg_latency_ms"] is not None
        else 0.0
    )

    counts_by_source = {row["source_type"]: row["cnt"] for row in source_rows}

    return {
        "total_requests": total_requests,
        "cache_hits": cache_hits,
        "cache_hit_rate_pct": cache_hit_rate_pct,
        "avg_latency_ms": avg_latency_ms,
        "counts_by_source": counts_by_source,
        "thumbs_up": summary["thumbs_up"] or 0,
        "thumbs_down": summary["thumbs_down"] or 0,
    }


init_db()

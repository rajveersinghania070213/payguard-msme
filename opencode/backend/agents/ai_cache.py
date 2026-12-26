"""Local SQLite SHA-256 prompt/response cache (₹0 compute on re-runs, zero free-tier quota burn).

Every document / email / agent input is hashed before a model call; identical re-runs return the
stored structured response from `data/ai_cache.sqlite3` (WAL mode, no external service).
"""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any

from config import settings
from workspaces import active_ai_cache_path

log = logging.getLogger("payguard.ai_cache")

_LOCK = threading.RLock()
_INITIALISED: set[str] = set()


def _db_path() -> str:
    # Per-workspace SQLite cache so identical prompts never leak cached answers across tenants.
    return str(active_ai_cache_path())


def _connect() -> sqlite3.Connection:
    path = _db_path()
    conn = sqlite3.connect(path, timeout=10.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=8000")
    if path not in _INITIALISED:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ai_cache (
                cache_key TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                model TEXT NOT NULL,
                provider TEXT,
                response_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                last_hit_at TEXT,
                hits INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.commit()
        _INITIALISED.add(path)
    return conn


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _canonical(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray)):
        return {"sha256": hashlib.sha256(bytes(value)).hexdigest(), "len": len(value)}
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {str(k): _canonical(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (list, tuple, set)):
        return [_canonical(v) for v in value]
    return str(value)


def make_key(kind: str, model: str, payload: Any) -> str:
    """Deterministic SHA-256 cache key over kind + model + canonical payload."""
    material = json.dumps(
        {"kind": kind, "model": model, "payload": _canonical(payload)},
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def get(key: str) -> dict[str, Any] | None:
    """Return cached wrapper {"data": ..., "method": ..., "provider": ...} and bump hit counter."""
    if not settings.ai_cache_enabled:
        return None
    try:
        with _LOCK:
            conn = _connect()
            try:
                row = conn.execute(
                    "SELECT response_json FROM ai_cache WHERE cache_key = ?", (key,)
                ).fetchone()
                if row is None:
                    return None
                conn.execute(
                    "UPDATE ai_cache SET hits = hits + 1, last_hit_at = ? WHERE cache_key = ?",
                    (_now(), key),
                )
                conn.commit()
                return json.loads(row[0])
            finally:
                conn.close()
    except Exception as exc:  # cache must never break a request
        log.warning("ai_cache get failed: %s", exc)
        return None


def put(key: str, *, kind: str, model: str, provider: str, data: dict[str, Any], method: str) -> None:
    if not settings.ai_cache_enabled:
        return
    wrapper = {"data": data, "method": method, "provider": provider}
    try:
        with _LOCK:
            conn = _connect()
            try:
                conn.execute(
                    """
                    INSERT INTO ai_cache (cache_key, kind, model, provider, response_json, created_at, hits)
                    VALUES (?, ?, ?, ?, ?, ?, 0)
                    ON CONFLICT(cache_key) DO UPDATE SET
                        response_json = excluded.response_json,
                        kind = excluded.kind,
                        model = excluded.model,
                        provider = excluded.provider
                    """,
                    (key, kind, model, provider, json.dumps(wrapper, ensure_ascii=False), _now()),
                )
                conn.commit()
            finally:
                conn.close()
    except Exception as exc:
        log.warning("ai_cache put failed: %s", exc)


def stats() -> dict[str, Any]:
    """Cache observability for /api/health and /api/integrations."""
    path = _db_path()
    base: dict[str, Any] = {
        "enabled": bool(settings.ai_cache_enabled),
        "path": path,
        "entries": 0,
        "hits": 0,
        "kinds": {},
        "size_bytes": 0,
    }
    if not settings.ai_cache_enabled:
        return base
    try:
        with _LOCK:
            conn = _connect()
            try:
                entries, hits = conn.execute("SELECT COUNT(*), COALESCE(SUM(hits), 0) FROM ai_cache").fetchone()
                kinds = {
                    str(k): int(n)
                    for k, n in conn.execute("SELECT kind, COUNT(*) FROM ai_cache GROUP BY kind").fetchall()
                }
                base.update({"entries": int(entries or 0), "hits": int(hits or 0), "kinds": kinds})
            finally:
                conn.close()
        import os

        if os.path.exists(path):
            base["size_bytes"] = os.path.getsize(path)
    except Exception as exc:
        base["error"] = str(exc)
    return base


def clear(kind: str | None = None) -> int:
    """Delete cached entries (all or one kind). Returns rows removed."""
    try:
        with _LOCK:
            conn = _connect()
            try:
                if kind:
                    cur = conn.execute("DELETE FROM ai_cache WHERE kind = ?", (kind,))
                else:
                    cur = conn.execute("DELETE FROM ai_cache")
                conn.commit()
                return int(cur.rowcount or 0)
            finally:
                conn.close()
    except Exception as exc:
        log.warning("ai_cache clear failed: %s", exc)
        return 0

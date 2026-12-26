"""Supabase Auth bearer-token verification and the workspace dependency.

Every protected route resolves `require_workspace`, which:

1. reads `Authorization: Bearer <supabase access token>`,
2. verifies the token with Supabase Auth (`GET /auth/v1/user`, anon key only, short TTL cache),
3. lazily opens the caller's private workspace (empty on first sign-in),
4. binds it to the request ContextVar for the lifetime of the request.

The service-role key is never used or required by the backend. Tests override the
`require_workspace` dependency through `app.dependency_overrides`.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import threading
import time
import weakref
from dataclasses import dataclass
from typing import Any, AsyncIterator

import httpx
from fastapi import HTTPException, Request

from config import settings
from workspaces import WorkspaceContext, open_workspace, workspace_scope

log = logging.getLogger("payguard.auth")

_CACHE_LOCK = threading.RLock()
_TOKEN_CACHE: dict[str, tuple[float, AuthUser]] = {}
_CACHE_MAX = 512
_AUTH_TIMEOUT_FALLBACK_S = 10.0
_AUTH_ATTEMPTS = 2

# Per-event-loop, per-token locks: concurrent first requests from one browser tab all carry the
# same access token, so without single-flight they would each call Supabase and could race into a
# timeout. Keyed weakly by loop so tests using multiple `asyncio.run(...)` calls stay isolated.
_LOOP_LOCKS: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Lock]]" = (
    weakref.WeakKeyDictionary()
)


def _token_lock(key: str) -> asyncio.Lock:
    """Return the asyncio.Lock for this (running loop, token hash) pair."""
    loop = asyncio.get_running_loop()
    locks = _LOOP_LOCKS.get(loop)
    if locks is None:
        locks = {}
        _LOOP_LOCKS[loop] = locks
    lock = locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        locks[key] = lock
    return lock


@dataclass(frozen=True)
class AuthUser:
    id: str
    email: str = ""
    name: str = ""
    company: str = ""
    role: str = "owner"
    avatar_url: str | None = None


def parse_auth_user(payload: dict[str, Any]) -> AuthUser:
    """Map a Supabase Auth user object (from /auth/v1/user) to AuthUser."""
    meta = payload.get("user_metadata")
    meta = meta if isinstance(meta, dict) else {}
    email = str(payload.get("email") or "").strip()

    def _txt(key: str) -> str:
        val = meta.get(key)
        return str(val).strip() if isinstance(val, (str, int, float)) else ""

    name = _txt("full_name") or _txt("name")
    company = _txt("company_name") or _txt("company")
    role = (_txt("role") or "owner").lower()
    avatar = _txt("avatar_url") or None
    return AuthUser(
        id=str(payload.get("id") or "").strip(),
        email=email,
        name=name,
        company=company,
        role=role,
        avatar_url=avatar,
    )


def _cache_get(key: str) -> AuthUser | None:
    now = time.monotonic()
    with _CACHE_LOCK:
        entry = _TOKEN_CACHE.get(key)
        if entry is None:
            return None
        expires_at, user = entry
        if expires_at <= now:
            _TOKEN_CACHE.pop(key, None)
            return None
        return user


def _cache_put(key: str, user: AuthUser, ttl: float) -> None:
    if ttl <= 0:
        return
    now = time.monotonic()
    with _CACHE_LOCK:
        if len(_TOKEN_CACHE) >= _CACHE_MAX:
            # Drop expired entries first, then the oldest half if still too large.
            for k in [k for k, (exp, _u) in _TOKEN_CACHE.items() if exp <= now]:
                _TOKEN_CACHE.pop(k, None)
            if len(_TOKEN_CACHE) >= _CACHE_MAX:
                for k in sorted(_TOKEN_CACHE, key=lambda k: _TOKEN_CACHE[k][0])[: _CACHE_MAX // 2]:
                    _TOKEN_CACHE.pop(k, None)
        _TOKEN_CACHE[key] = (now + ttl, user)


def clear_token_cache() -> None:
    with _CACHE_LOCK:
        _TOKEN_CACHE.clear()


async def _fetch_supabase_user(raw: str) -> dict[str, Any]:
    """Call Supabase `GET /auth/v1/user` (anon key + bearer token), retrying once on transport errors."""
    url = settings.supabase_url.rstrip("/") + "/auth/v1/user"
    headers = {
        "apikey": settings.supabase_anon_key,
        "Authorization": f"Bearer {raw}",
        "Accept": "application/json",
    }
    timeout_s = float(settings.supabase_auth_timeout_s or _AUTH_TIMEOUT_FALLBACK_S)
    last_exc: Exception | None = None
    for attempt in range(_AUTH_ATTEMPTS):
        try:
            async with httpx.AsyncClient(timeout=timeout_s) as client:
                resp = await client.get(url, headers=headers)
        except Exception as exc:
            last_exc = exc
            if attempt + 1 < _AUTH_ATTEMPTS:
                # A freshly issued token can hit a slow/rate-limited Supabase edge; one quick retry
                # usually succeeds and keeps the first dashboard load from flashing a 503 state.
                await asyncio.sleep(0.25)
                continue
            log.warning("Supabase token verification request failed: %r", exc)
            raise HTTPException(
                status_code=503, detail="Authentication service is unreachable. Try again."
            ) from exc
        if resp.status_code != 200:
            raise HTTPException(
                status_code=401,
                detail="Your session is invalid or has expired. Sign in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        try:
            payload = resp.json()
        except Exception as exc:
            raise HTTPException(status_code=401, detail="Invalid authentication response.") from exc
        if not isinstance(payload, dict):
            raise HTTPException(status_code=401, detail="Invalid authentication response.")
        return payload
    raise HTTPException(status_code=503, detail="Authentication service is unreachable. Try again.") from last_exc


async def verify_supabase_token(token: str) -> AuthUser:
    """Validate a Supabase access token and return the user. Raises HTTPException on failure."""
    raw = (token or "").strip()
    if not raw:
        raise HTTPException(
            status_code=401, detail="Sign in to access your workspace.", headers={"WWW-Authenticate": "Bearer"}
        )
    key = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    cached = _cache_get(key)
    if cached is not None:
        return cached

    if not settings.supabase_auth_configured:
        raise HTTPException(
            status_code=503,
            detail="Backend authentication is not configured (set SUPABASE_URL and SUPABASE_ANON_KEY).",
        )

    # Single-flight: the first caller verifies with Supabase; parallel callers with the same token
    # wait on this lock and then receive the cached AuthUser instead of stampeding Supabase.
    async with _token_lock(key):
        cached = _cache_get(key)
        if cached is not None:
            return cached
        payload = await _fetch_supabase_user(raw)
        user = parse_auth_user(payload)
        if not user.id:
            raise HTTPException(status_code=401, detail="Invalid authentication response.")
        _cache_put(key, user, float(settings.auth_cache_ttl_s or 0.0))
        return user


async def require_workspace(request: Request) -> AsyncIterator[WorkspaceContext]:
    """FastAPI dependency: authenticate the bearer token and bind the caller's workspace."""
    header = request.headers.get("authorization") or ""
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(
            status_code=401,
            detail="Sign in to access your workspace.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = await verify_supabase_token(token.strip())
    try:
        ws = await open_workspace(
            user.id,
            email=user.email,
            name=user.name,
            company=user.company,
            role=user.role,
        )
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="Invalid account identifier.") from exc
    with workspace_scope(ws):
        yield ws


def peek_user_from_token(token: str) -> AuthUser | None:
    """Return a cached verified user without calling Supabase (best-effort; sync)."""
    key = hashlib.sha256((token or "").strip().encode("utf-8")).hexdigest()
    return _cache_get(key)


__all__ = [
    "AuthUser", "parse_auth_user", "verify_supabase_token", "require_workspace",
    "clear_token_cache", "peek_user_from_token",
]

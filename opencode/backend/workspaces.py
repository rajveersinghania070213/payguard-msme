"""Per-user workspace isolation for PayGuard MSME.

Every authenticated Supabase user owns a private workspace with its own:

    data/workspaces/<workspace_id>/
        workspace.json        metadata (id, telegram routing token, name, company, ...)
        payguard.db           SQLite database (cases, drafts, buyers, suppliers, agent runs)
        uploads/              uploaded PO / GRN / e-way bill / tax invoice files
        comms_store.json      mock email/WhatsApp threads, HITL drafts, outbox
        accounting_store.json mock Tally / Zoho ledger
        ai_cache.sqlite3      SHA-256 prompt/response cache (no cross-tenant cache hits)
        accounting_inbox/     CSV sales-register inbox (+ processed/, failed/)
        voice_notes/          Telegram voice notes

A ContextVar (`current_workspace`) routes every path/store/session lookup to the caller's
workspace. HTTP requests get it from `auth.require_workspace`; scheduler jobs, the CSV inbox
watcher and the Telegram webhook explicitly enter `workspace_scope(ws)` for each workspace.
Outside a workspace scope (unit tests / legacy helpers) `active_*` helpers fall back to the
global `settings.data_path` directory.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
import threading
import time
import uuid
import weakref
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator, Iterator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from config import settings

log = logging.getLogger("payguard.workspaces")

# Supabase user ids (UUIDs) and test ids (`test-primary`, `test-alpha`) match this pattern.
WORKSPACE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
TOKEN_RE = re.compile(r"^[a-f0-9]{6,32}$")

_FS_RETRIES = 25
_FS_RETRY_DELAY = 0.03


@dataclass
class WorkspaceContext:
    """Everything needed to operate inside one tenant workspace."""

    id: str
    token: str
    data_dir: Path
    db_url: str
    engine: AsyncEngine
    sessionmaker: async_sessionmaker[AsyncSession]
    email: str = ""
    name: str = ""
    company: str = ""
    role: str = "owner"
    created_at: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    # -- workspace-local paths -------------------------------------------------
    @property
    def db_path(self) -> Path:
        return self.data_dir / "payguard.db"

    @property
    def uploads_dir(self) -> Path:
        p = self.data_dir / "uploads"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def accounting_csv_dir(self) -> Path:
        p = self.data_dir / "accounting_inbox"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def ai_cache_path(self) -> Path:
        return self.data_dir / "ai_cache.sqlite3"

    @property
    def voice_dir(self) -> Path:
        p = self.data_dir / "voice_notes"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def metadata_path(self) -> Path:
        return self.data_dir / "workspace.json"

    def public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "telegram_code": self.token,
            "email": self.email,
            "name": self.name,
            "company": self.company,
            "role": self.role or "owner",
            "created_at": self.created_at,
        }


# ─────────────────────────────────────────────────────────────────────────────
# Workspace context (ContextVar)
# ─────────────────────────────────────────────────────────────────────────────
_current_ws: ContextVar[WorkspaceContext | None] = ContextVar("payguard_workspace", default=None)


def current_workspace() -> WorkspaceContext | None:
    return _current_ws.get()


def require_workspace_ctx() -> WorkspaceContext:
    ws = _current_ws.get()
    if ws is None:
        raise RuntimeError("No PayGuard workspace is active for this operation")
    return ws


@contextmanager
def workspace_scope(ws: WorkspaceContext) -> Iterator[WorkspaceContext]:
    """Bind `ws` as the active workspace for the current task/thread."""
    token: Token = _current_ws.set(ws)
    try:
        yield ws
    finally:
        _current_ws.reset(token)


def active_data_dir() -> Path:
    """Data directory for the active workspace (falls back to global data dir outside a scope)."""
    ws = _current_ws.get()
    return ws.data_dir if ws is not None else settings.data_path


def active_uploads_dir() -> Path:
    ws = _current_ws.get()
    p = ws.uploads_dir if ws is not None else settings.uploads_path
    p.mkdir(parents=True, exist_ok=True)
    return p


def active_accounting_csv_dir() -> Path:
    ws = _current_ws.get()
    if ws is not None:
        return ws.accounting_csv_dir
    p = settings.data_path / "accounting_inbox"
    p.mkdir(parents=True, exist_ok=True)
    return p


def active_ai_cache_path() -> Path:
    ws = _current_ws.get()
    return ws.ai_cache_path if ws is not None else settings.ai_cache_path


def active_voice_dir() -> Path:
    ws = _current_ws.get()
    if ws is not None:
        return ws.voice_dir
    p = settings.data_path / "voice_notes"
    p.mkdir(parents=True, exist_ok=True)
    return p


def active_telegram_token() -> str | None:
    ws = _current_ws.get()
    return ws.token if ws is not None else None


# ─────────────────────────────────────────────────────────────────────────────
# Metadata helpers
# ─────────────────────────────────────────────────────────────────────────────
def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def workspace_token(workspace_id: str) -> str:
    """Short, stable, non-secret routing code used in Telegram callback data."""
    return hashlib.sha256(f"payguard-workspace-token:{workspace_id}".encode("utf-8")).hexdigest()[:10]


def validate_workspace_id(workspace_id: str) -> str:
    wid = (workspace_id or "").strip()
    if not WORKSPACE_ID_RE.match(wid) or ".." in wid:
        raise ValueError("Invalid workspace identifier")
    return wid


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError:
        return None
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(data, ensure_ascii=False, indent=2))
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        for attempt in range(_FS_RETRIES):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == _FS_RETRIES - 1:
                    raise
                time.sleep(_FS_RETRY_DELAY)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _root_meta_path() -> Path:
    """Optional workspace metadata stored directly in the data dir (used by the test harness)."""
    return settings.data_path / "workspace.json"


def workspace_dir_for(workspace_id: str) -> Path:
    wid = validate_workspace_id(workspace_id)
    root_meta = _read_json(_root_meta_path())
    if root_meta and str(root_meta.get("id") or "") == wid:
        return settings.data_path
    return settings.workspaces_root / wid


def _normalise_meta(raw: dict[str, Any], workspace_id: str) -> dict[str, Any]:
    return {
        "id": workspace_id,
        "token": workspace_token(workspace_id),
        "email": str(raw.get("email") or ""),
        "name": str(raw.get("name") or ""),
        "company": str(raw.get("company") or ""),
        "role": str(raw.get("role") or "owner"),
        "created_at": str(raw.get("created_at") or _now_iso()),
        "schema_version": 1,
    }


def _discover_metas() -> list[tuple[dict[str, Any], Path]]:
    """All known workspaces on disk: root test workspace (if any) + workspaces/<id>/."""
    found: list[tuple[dict[str, Any], Path]] = []
    seen: set[str] = set()
    root_data = settings.data_path
    root_meta = _read_json(root_data / "workspace.json")
    if root_meta:
        wid = str(root_meta.get("id") or "")
        if WORKSPACE_ID_RE.match(wid):
            found.append((_normalise_meta(root_meta, wid), root_data))
            seen.add(wid)
    ws_root = settings.data_path / "workspaces"
    if ws_root.exists():
        try:
            children = sorted(ws_root.iterdir(), key=lambda p: p.name)
        except OSError:
            children = []
        for child in children:
            if not child.is_dir() or child.name in seen:
                continue
            meta = _read_json(child / "workspace.json")
            if not meta:
                continue
            wid = str(meta.get("id") or child.name)
            if wid != child.name or not WORKSPACE_ID_RE.match(wid):
                continue
            found.append((_normalise_meta(meta, wid), child))
            seen.add(wid)
    return found


# ─────────────────────────────────────────────────────────────────────────────
# Engines + schema
# ─────────────────────────────────────────────────────────────────────────────
_ENGINES: dict[str, tuple[AsyncEngine, async_sessionmaker[AsyncSession]]] = {}
_ENGINES_LOCK = threading.RLock()
# db_url → (st_dev, st_ino) of payguard.db once the schema was created. Storing the file
# identity (not just the URL) means a workspace DB that is deleted/reset on disk while the
# backend is running is detected and re-initialised on the next request instead of 500ing.
_SCHEMA_READY: dict[str, tuple[int, int]] = {}
# Per-(event loop, db_url) locks so concurrent first requests for the same brand-new workspace
# do not race CREATE TABLE against each other (one request creates the schema, the rest wait and
# reuse it). Keyed weakly by loop so tests that spin up several `asyncio.run(...)` loops stay isolated.
_SCHEMA_LOCKS: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Lock]]" = (
    weakref.WeakKeyDictionary()
)


def _schema_lock(db_url: str) -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    locks = _SCHEMA_LOCKS.get(loop)
    if locks is None:
        locks = {}
        _SCHEMA_LOCKS[loop] = locks
    lock = locks.get(db_url)
    if lock is None:
        lock = asyncio.Lock()
        locks[db_url] = lock
    return lock


def _db_file_stamp(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    if st.st_size <= 0:
        return None
    return (int(st.st_dev), int(st.st_ino))


def make_workspace_engine(db_url: str) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """Create an async engine. NullPool avoids cross-event-loop reuse and keeps Windows files free."""
    eng = create_async_engine(db_url, echo=False, future=True, poolclass=NullPool)
    if db_url.startswith("sqlite"):
        @event.listens_for(eng.sync_engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _conn_record):  # pragma: no cover - driver hook
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA busy_timeout=5000")
            finally:
                cursor.close()
    maker = async_sessionmaker(eng, class_=AsyncSession, expire_on_commit=False)
    return eng, maker


def _engine_for(db_url: str) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    with _ENGINES_LOCK:
        cached = _ENGINES.get(db_url)
        if cached is not None:
            return cached
        eng, maker = make_workspace_engine(db_url)
        _ENGINES[db_url] = (eng, maker)
        return eng, maker


async def _create_schema(ws: WorkspaceContext) -> None:
    """Create every missing table/index for `ws` (SQLAlchemy `create_all` is checkfirst)."""
    import models  # noqa: F401  (register mappers)

    from database import Base

    async with ws.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def _ensure_schema(ws: WorkspaceContext) -> None:
    stamp = _db_file_stamp(ws.db_path)
    if stamp is not None and _SCHEMA_READY.get(ws.db_url) == stamp:
        return
    async with _schema_lock(ws.db_url):
        # Re-check inside the lock: a parallel first request may have just initialised the DB.
        stamp = _db_file_stamp(ws.db_path)
        if stamp is not None and _SCHEMA_READY.get(ws.db_url) == stamp:
            return
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                await _create_schema(ws)
                last_exc = None
                break
            except Exception as exc:
                # Another process/connection may have created the tables first (checkfirst race);
                # retry briefly so a cross-process first boot does not surface as a 500.
                last_exc = exc
                await asyncio.sleep(0.05 * (attempt + 1))
        if last_exc is not None:
            raise last_exc
        fresh = _db_file_stamp(ws.db_path)
        if fresh is not None:
            _SCHEMA_READY[ws.db_url] = fresh
        else:  # e.g. in-memory DBs without a file on disk
            _SCHEMA_READY.pop(ws.db_url, None)


async def _open_at(meta_raw: dict[str, Any], data_dir: Path, *, ensure_watcher: bool = True) -> WorkspaceContext:
    wid = validate_workspace_id(str(meta_raw.get("id") or data_dir.name))
    data_dir.mkdir(parents=True, exist_ok=True)
    uploads = data_dir / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    (data_dir / "accounting_inbox").mkdir(parents=True, exist_ok=True)

    meta_path = data_dir / "workspace.json"
    existing = _read_json(meta_path)
    meta = _normalise_meta(existing or meta_raw, wid)
    # Refresh identity from the latest verified Supabase token when it carries values.
    for key in ("email", "name", "company", "role"):
        incoming = str(meta_raw.get(key) or "").strip()
        if incoming and meta.get(key) != incoming:
            meta[key] = incoming
    stored = _normalise_meta(existing, wid) if existing is not None else None
    if stored != meta:
        _write_json_atomic(meta_path, meta)

    db_file = data_dir / "payguard.db"
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    engine, maker = _engine_for(db_url)
    ws = WorkspaceContext(
        id=wid,
        token=meta["token"],
        data_dir=data_dir,
        db_url=db_url,
        engine=engine,
        sessionmaker=maker,
        email=meta.get("email", ""),
        name=meta.get("name", ""),
        company=meta.get("company", ""),
        role=meta.get("role", "owner"),
        created_at=meta.get("created_at", ""),
    )
    await _ensure_schema(ws)
    if ensure_watcher:
        try:
            from services.csv_watcher import ensure_workspace_watcher

            ensure_workspace_watcher(ws)
        except Exception as exc:  # pragma: no cover - watcher must never block auth
            log.debug("Workspace watcher not started for %s: %s", wid, exc)
    return ws


async def open_workspace(
    workspace_id: str,
    *,
    email: str = "",
    name: str = "",
    company: str = "",
    role: str = "owner",
    base_dir: Path | str | None = None,
    ensure_watcher: bool = True,
) -> WorkspaceContext:
    """Create (lazily, empty) or reopen the workspace for `workspace_id`."""
    wid = validate_workspace_id(workspace_id)
    if base_dir is not None:
        data_dir = Path(base_dir)
    else:
        data_dir = workspace_dir_for(wid)
    meta = {"id": wid, "email": email, "name": name, "company": company, "role": role or "owner"}
    return await _open_at(meta, data_dir, ensure_watcher=ensure_watcher)


async def list_workspaces() -> list[WorkspaceContext]:
    """Open every workspace currently on disk (used by scheduler jobs, watchers, Telegram router)."""
    out: list[WorkspaceContext] = []
    for meta, data_dir in _discover_metas():
        try:
            out.append(await _open_at(meta, data_dir))
        except Exception as exc:  # pragma: no cover - a corrupt workspace must not break others
            log.warning("Skipping workspace %s: %s", meta.get("id"), exc)
    return out


async def workspace_by_id(workspace_id: str) -> WorkspaceContext | None:
    try:
        wid = validate_workspace_id(workspace_id)
    except ValueError:
        return None
    for meta, data_dir in _discover_metas():
        if meta["id"] == wid:
            return await _open_at(meta, data_dir)
    return None


async def workspace_by_token(token: str) -> WorkspaceContext | None:
    tok = (token or "").strip().lower()
    if not TOKEN_RE.match(tok):
        return None
    for meta, data_dir in _discover_metas():
        if meta["token"] == tok:
            return await _open_at(meta, data_dir)
    return None


async def remove_workspace(workspace_id: str) -> bool:
    """Delete a workspace directory + cached engine. Refuses to delete the test root workspace."""
    try:
        wid = validate_workspace_id(workspace_id)
    except ValueError:
        return False
    target: Path | None = None
    for meta, data_dir in _discover_metas():
        if meta["id"] == wid:
            target = data_dir
            break
    if target is None:
        return False
    root = settings.workspaces_root.resolve()
    resolved = target.resolve()
    if resolved == root or root not in resolved.parents:
        # Root-level test workspace owns settings.data_path; never delete it.
        return False
    try:
        from services.csv_watcher import stop_workspace_watcher

        stop_workspace_watcher(wid)
    except Exception:
        pass
    db_url = f"sqlite+aiosqlite:///{(resolved / 'payguard.db').as_posix()}"
    with _ENGINES_LOCK:
        entry = _ENGINES.pop(db_url, None)
        _SCHEMA_READY.pop(db_url, None)
    if entry is not None:
        try:
            await entry[0].dispose()
        except Exception:
            pass
    for attempt in range(_FS_RETRIES):
        try:
            shutil.rmtree(resolved)
            break
        except FileNotFoundError:
            break
        except OSError:
            if attempt == _FS_RETRIES - 1:
                log.warning("Could not fully delete workspace %s", wid)
            time.sleep(_FS_RETRY_DELAY)
    try:
        from mcp_servers import telegram as telegram_mod

        telegram_mod.forget_chat_bindings(wid)
    except Exception:
        pass
    return True


def clear_directory_files(path: Path) -> None:
    """Remove regular files directly inside `path` (non-recursive, best effort)."""
    try:
        if not path.exists():
            return
        for child in path.iterdir():
            if child.is_file():
                try:
                    child.unlink()
                except OSError:
                    pass
    except OSError:
        pass


# ─────────────────────────────────────────────────────────────────────────────
# Sessions
# ─────────────────────────────────────────────────────────────────────────────
@asynccontextmanager
async def open_session(ws: WorkspaceContext) -> AsyncIterator[AsyncSession]:
    """Session bound to `ws` with commit-on-success / rollback-on-error semantics."""
    session = ws.sessionmaker()
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


def ensure_workspace_layer() -> None:
    """Create the workspace root eagerly at API startup (does not create any tenant workspace)."""
    settings.workspaces_root.mkdir(parents=True, exist_ok=True)


__all__ = [
    "WORKSPACE_ID_RE", "WorkspaceContext", "current_workspace", "require_workspace_ctx",
    "workspace_scope", "active_data_dir", "active_uploads_dir", "active_accounting_csv_dir",
    "active_ai_cache_path", "active_voice_dir", "active_telegram_token", "workspace_token",
    "validate_workspace_id", "workspace_dir_for", "open_workspace", "list_workspaces",
    "workspace_by_id", "workspace_by_token", "remove_workspace", "open_session",
    "clear_directory_files", "ensure_workspace_layer", "make_workspace_engine",
]

"""Watchdog-based CSV inbox watcher for free accounting imports (Tally sales register exports).

Every workspace owns a private `accounting_inbox/` folder (`data/workspaces/<id>/accounting_inbox`).
Drop a `.csv` file into it and it is matched to that workspace's cases and synced to Tally Prime /
Zoho automatically. Processed files are archived under `processed/` by
`services.accounting.import_csv_folder`; unparseable files are moved to `failed/`.

Reliability details:
  • Startup sweep — any `.csv` already sitting in a workspace inbox when the API starts is imported.
  • Debounced — `created` / `modified` / `moved` events wait for a quiet window, so a file that is
    still being written or copied is never read half-way.
  • Retried — a file that cannot be parsed yet (still flushing / locked) is retried a few times,
    then moved to `failed/` instead of being silently left in the inbox forever.

Multi-tenant isolation: one watcher instance per workspace (`_watchers[workspace_id]`), created
lazily when the workspace is first opened and at startup for every workspace already on disk. The
import pass runs inside that workspace's context (`workspace_scope`) so the DB session, comms and
accounting stores are strictly the workspace's own.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from config import settings
from database import session_scope

if TYPE_CHECKING:  # pragma: no cover
    from workspaces import WorkspaceContext

log = logging.getLogger("payguard.csv_watcher")

DEFAULT_SETTLE_SECONDS = 0.8
DEFAULT_RETRY_SECONDS = 1.5
DEFAULT_MAX_STUCK_ATTEMPTS = 4

Importer = Callable[[Path], Awaitable[dict[str, Any]]]

_watchers: dict[str, "CsvInboxWatcher"] = {}
_watchers_lock = threading.RLock()
_loop: asyncio.AbstractEventLoop | None = None


def _unique_target(directory: Path, name: str) -> Path:
    """Avoid overwriting an existing archived CSV with the same name."""
    target = directory / name
    if not target.exists():
        return target
    stem, suffix = Path(name).stem, Path(name).suffix
    return directory / f"{stem}-{uuid.uuid4().hex[:8]}{suffix}"


class CsvInboxWatcher:
    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        directory: Path | str | None = None,
        *,
        settle_seconds: float = DEFAULT_SETTLE_SECONDS,
        retry_seconds: float = DEFAULT_RETRY_SECONDS,
        max_stuck_attempts: int = DEFAULT_MAX_STUCK_ATTEMPTS,
        importer: Importer | None = None,
        workspace: "WorkspaceContext | None" = None,
    ) -> None:
        self.loop = loop
        self.workspace = workspace
        self.workspace_id = workspace.id if workspace is not None else None
        if directory:
            self.directory = Path(directory)
        elif workspace is not None:
            self.directory = workspace.accounting_csv_dir
        else:
            self.directory = settings.accounting_csv_path
        self.settle_seconds = max(0.0, float(settle_seconds))
        self.retry_seconds = max(0.05, float(retry_seconds))
        self.max_stuck_attempts = max(1, int(max_stuck_attempts))
        self._importer = importer
        self._observer: Any = None
        self._handler: Any = None
        self._lock = threading.Lock()
        self._dirty = False
        self._scheduled = False
        self._stopped = False
        self._retry_handle: asyncio.TimerHandle | None = None
        # file path -> ((size, mtime_ns), attempts) for files still sitting in the inbox
        self._stuck: dict[str, tuple[tuple[int, int], int]] = {}
        self.last_run_at: str | None = None
        self.last_error: str | None = None

    # ── lifecycle ────────────────────────────────────────────────────────
    def start(self) -> bool:
        try:
            from watchdog.events import FileSystemEventHandler
            from watchdog.observers import Observer
        except Exception as exc:  # pragma: no cover - optional dependency missing
            log.warning("watchdog unavailable (%s); CSV watcher disabled", exc)
            return False
        self.directory.mkdir(parents=True, exist_ok=True)
        watcher = self

        class _Handler(FileSystemEventHandler):
            def _notify(self, raw_path: Any) -> None:
                try:
                    watcher._on_event(str(raw_path))
                except Exception as exc:  # pragma: no cover - defensive
                    log.debug("CSV watcher event error: %s", exc)

            def on_created(self, event):  # type: ignore[override]
                if not getattr(event, "is_directory", False):
                    self._notify(getattr(event, "src_path", ""))

            def on_modified(self, event):  # type: ignore[override]
                if not getattr(event, "is_directory", False):
                    self._notify(getattr(event, "src_path", ""))

            def on_moved(self, event):  # type: ignore[override]
                if not getattr(event, "is_directory", False):
                    self._notify(getattr(event, "dest_path", getattr(event, "src_path", "")))

        self._handler = _Handler()
        self._observer = Observer()
        self._observer.daemon = True
        self._observer.schedule(self._handler, str(self.directory), recursive=False)
        self._observer.start()
        log.info("CSV accounting inbox watcher started on %s", self.directory)
        # Catch up on files dropped while the API was offline.
        if self._csv_files():
            self._schedule()
        return True

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            self._scheduled = False
            self._dirty = False
            handle = self._retry_handle
            self._retry_handle = None
        if handle is not None:
            try:
                handle.cancel()
            except Exception:
                pass
        if self._observer is not None:
            try:
                self._observer.stop()
                self._observer.join(timeout=2)
            except Exception:
                pass
            self._observer = None

    def running(self) -> bool:
        obs = self._observer
        try:
            return bool(obs is not None and obs.is_alive())
        except Exception:
            return False

    # ── event handling / debounce ────────────────────────────────────────
    def _is_inbox_csv(self, path: Path) -> bool:
        if path.suffix.lower() != ".csv":
            return False
        if path.name.startswith(("~$", ".")):
            return False
        if path.parent.name.lower() in ("processed", "failed"):
            return False
        try:
            return path.parent.resolve() == self.directory.resolve()
        except OSError:
            return True

    def _on_event(self, path: str) -> None:
        if not path:
            return
        p = Path(path)
        if not self._is_inbox_csv(p):
            return
        self._schedule()

    def _schedule(self) -> None:
        """Mark work pending and make sure exactly one coordinator is running."""
        spawn = False
        with self._lock:
            if self._stopped:
                return
            self._dirty = True
            if not self._scheduled:
                self._scheduled = True
                spawn = True
        if spawn:
            self._spawn()

    def _spawn(self) -> None:
        try:
            if self.loop.is_running():
                asyncio.run_coroutine_threadsafe(self._coordinator(), self.loop)
            else:
                with self._lock:
                    self._scheduled = False
        except Exception as exc:  # pragma: no cover - loop shutting down
            log.debug("CSV watcher could not schedule import: %s", exc)
            with self._lock:
                self._scheduled = False

    def _arm_retry(self) -> None:
        with self._lock:
            old = self._retry_handle
            self._retry_handle = None
        if old is not None:
            try:
                old.cancel()
            except Exception:
                pass
        try:
            self._retry_handle = self.loop.call_later(self.retry_seconds, self._schedule)
        except RuntimeError:  # loop closed
            pass

    def _csv_files(self) -> list[Path]:
        from mcp_servers.tally import list_csv_files

        return list_csv_files(self.directory)

    async def _coordinator(self) -> None:
        while True:
            # Wait for a quiet window: any new event during the sleep restarts the wait.
            while True:
                with self._lock:
                    if self._stopped:
                        self._scheduled = False
                        return
                    self._dirty = False
                if self.settle_seconds:
                    await asyncio.sleep(self.settle_seconds)
                with self._lock:
                    if self._stopped:
                        self._scheduled = False
                        return
                    if not self._dirty:
                        break

            with self._lock:
                # a fresh batch supersedes any pending retry timer
                handle = self._retry_handle
                self._retry_handle = None
            if handle is not None:
                try:
                    handle.cancel()
                except Exception:
                    pass

            out: dict[str, Any] | None = None
            try:
                out = await self._run_import()
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"
                log.warning("CSV watcher import failed: %s", exc)

            needs_retry = self._handle_leftovers(out)
            with self._lock:
                if self._stopped:
                    self._scheduled = False
                    return
                if self._dirty:
                    continue
                self._scheduled = False
            if needs_retry:
                self._arm_retry()
            return

    async def _run_import(self) -> dict[str, Any]:
        if self._importer is not None:
            out = await self._importer(self.directory)
        else:
            from services.accounting import import_csv_folder

            ws = self.workspace
            if ws is None and self.workspace_id:
                from workspaces import workspace_by_id

                ws = await workspace_by_id(self.workspace_id)
                self.workspace = ws
            if ws is not None:
                from workspaces import open_session, workspace_scope

                with workspace_scope(ws):
                    async with open_session(ws) as session:
                        out = await import_csv_folder(session, str(self.directory))
            else:
                # Caller is expected to have bound a workspace via `workspace_scope(...)`.
                async with session_scope() as session:
                    out = await import_csv_folder(session, str(self.directory))
        self.last_run_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if isinstance(out, dict) and out.get("rows"):
            self.last_error = None
            log.info(
                "CSV watcher imported %d/%d rows from %s",
                out.get("imported_count", 0), out.get("rows", 0), out.get("directory", self.directory),
            )
        return out if isinstance(out, dict) else {}

    def _handle_leftovers(self, out: dict[str, Any] | None) -> bool:
        """Retry (then quarantine) CSV files left in the inbox after an import pass."""
        leftover = self._csv_files()
        present = {str(p.resolve()) for p in leftover}
        for key in list(self._stuck):
            if key not in present:
                self._stuck.pop(key, None)
        if not leftover:
            return False

        failed_dir = self.directory / "failed"
        needs_retry = False
        for path in leftover:
            key = str(path.resolve())
            try:
                st = path.stat()
                sig = (st.st_size, st.st_mtime_ns)
            except OSError:
                continue
            prev = self._stuck.get(key)
            if prev is None or prev[0] != sig:
                attempts = 1
            else:
                attempts = prev[1] + 1
            self._stuck[key] = (sig, attempts)

            # Never quarantine on a transient importer exception (e.g. DB busy) — only after
            # clean import passes left the file untouched/empty/unparseable.
            if out is not None and attempts >= self.max_stuck_attempts:
                try:
                    failed_dir.mkdir(parents=True, exist_ok=True)
                    target = _unique_target(failed_dir, path.name)
                    path.replace(target)
                    self._stuck.pop(key, None)
                    self.last_error = f"CSV moved to failed/: {path.name}"
                    log.warning(
                        "CSV watcher could not parse %s after %d attempt(s); moved to %s",
                        path.name, attempts, target,
                    )
                except Exception as exc:
                    log.warning("CSV watcher could not move %s to failed/: %s", path.name, exc)
                    needs_retry = True
                continue
            needs_retry = True
        return needs_retry


# ─────────────────────────────────────────────────────────────────────────────
# Per-workspace watcher manager
# ─────────────────────────────────────────────────────────────────────────────
def _current_loop() -> asyncio.AbstractEventLoop | None:
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return _loop


def ensure_workspace_watcher(workspace: "WorkspaceContext") -> CsvInboxWatcher | None:
    """Start (or return) the private CSV inbox watcher for `workspace`."""
    if not settings.csv_watcher_enabled:
        return None
    with _watchers_lock:
        existing = _watchers.get(workspace.id)
        if existing is not None and existing.running():
            return existing
    loop = _current_loop()
    if loop is None:
        return None
    try:
        watcher = CsvInboxWatcher(loop, workspace.accounting_csv_dir, workspace=workspace)
        if not watcher.start():
            return None
    except Exception as exc:  # pragma: no cover - watcher must never break requests
        log.warning("Could not start CSV watcher for workspace %s: %s", workspace.id, exc)
        return None
    with _watchers_lock:
        old = _watchers.get(workspace.id)
        _watchers[workspace.id] = watcher
    if old is not None and old is not watcher:
        old.stop()
    return watcher


def stop_workspace_watcher(workspace_id: str) -> None:
    with _watchers_lock:
        watcher = _watchers.pop(workspace_id, None)
    if watcher is not None:
        watcher.stop()


async def start_csv_watchers(loop: asyncio.AbstractEventLoop) -> int:
    """Bind the running loop and start watchers for every workspace already on disk."""
    global _loop
    _loop = loop
    if not settings.csv_watcher_enabled:
        return 0
    from workspaces import list_workspaces

    for ws in await list_workspaces():
        ensure_workspace_watcher(ws)
    with _watchers_lock:
        return sum(1 for w in _watchers.values() if w.running())


def stop_csv_watchers() -> None:
    with _watchers_lock:
        watchers = list(_watchers.values())
        _watchers.clear()
    for watcher in watchers:
        try:
            watcher.stop()
        except Exception:
            pass


def watcher_status(workspace: "WorkspaceContext | None" = None) -> dict[str, Any]:
    from mcp_servers.tally import list_csv_files
    from workspaces import current_workspace

    ws = workspace if workspace is not None else current_workspace()
    if ws is not None:
        with _watchers_lock:
            w = _watchers.get(ws.id)
        directory = ws.accounting_csv_dir
    else:
        w = None
        directory = settings.accounting_csv_path
    return {
        "enabled": bool(settings.csv_watcher_enabled),
        "running": bool(w is not None and w.running()),
        "directory": str(directory),
        "pending_files": len(list_csv_files(directory)),
        "last_run_at": w.last_run_at if w is not None else None,
        "last_error": w.last_error if w is not None else None,
        "workspace_id": ws.id if ws is not None else None,
    }


# Backwards-compatible alias (older callers expected a single global watcher).
def start_csv_watcher(loop: asyncio.AbstractEventLoop) -> CsvInboxWatcher | None:  # pragma: no cover
    global _loop
    _loop = loop
    return None


__all__ = [
    "CsvInboxWatcher", "ensure_workspace_watcher", "stop_workspace_watcher",
    "start_csv_watchers", "stop_csv_watchers", "start_csv_watcher", "watcher_status",
]

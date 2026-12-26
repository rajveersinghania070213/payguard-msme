"""Shared pytest fixtures. Test DB is an isolated temp SQLite file; AI defaults to offline unless a test opts in.

Every HTTP test authenticates through an overridden `require_workspace` dependency that binds a
private temp workspace (`test-default` for header-less requests, or `X-Test-Workspace: <id>` for
multi-tenant isolation tests). Tests that exercise real bearer-token verification pop the override.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from typing import AsyncIterator

from fastapi import Request

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

_TMP_DIR = Path(tempfile.mkdtemp(prefix="payguard_test_"))
os.environ.setdefault("PAYGUARD_DATABASE_URL", f"sqlite+aiosqlite:///{(_TMP_DIR / 'test.db').as_posix()}")
os.environ.setdefault("PAYGUARD_DATA_DIR", str(_TMP_DIR / "data"))
os.environ.setdefault("PAYGUARD_AI_MODE", "offline")
os.environ.setdefault("PAYGUARD_SCHEDULER_ENABLED", "false")
os.environ.setdefault("PAYGUARD_CSV_WATCHER_ENABLED", "false")

import pytest  # noqa: E402

from config import settings  # noqa: E402

DEFAULT_TEST_WORKSPACE = "test-default"


async def _test_require_workspace(request: Request) -> AsyncIterator[object]:
    """Fake auth dependency: bind the workspace named in `X-Test-Workspace` (default `test-default`)."""
    from workspaces import open_workspace, validate_workspace_id, workspace_scope

    raw = (request.headers.get("x-test-workspace") or DEFAULT_TEST_WORKSPACE).strip()
    try:
        wid = validate_workspace_id(raw)
    except ValueError:
        wid = DEFAULT_TEST_WORKSPACE
    if wid == DEFAULT_TEST_WORKSPACE:
        # The default test workspace owns settings.data_path so direct `store.*` / uploads
        # assertions in legacy tests read the same files the API wrote during the request.
        ws = await open_workspace(
            wid, email="tester@payguard.test", name="Test Operator", company="Test Works",
            role="owner", base_dir=settings.data_path, ensure_watcher=False,
        )
    else:
        ws = await open_workspace(
            wid, email=f"{wid}@payguard.test", name=f"{wid} operator", company=f"{wid} Works",
            role="owner", ensure_watcher=False,
        )
    with workspace_scope(ws):
        yield ws


@pytest.fixture(autouse=True)
def _override_workspace_auth(monkeypatch):
    """Authenticate every TestClient request as a temp workspace unless a test removes the override."""
    from auth import require_workspace
    from main import app

    previous = app.dependency_overrides.get(require_workspace)
    app.dependency_overrides[require_workspace] = _test_require_workspace
    try:
        yield
    finally:
        if previous is None:
            app.dependency_overrides.pop(require_workspace, None)
        else:
            app.dependency_overrides[require_workspace] = previous


@pytest.fixture()
def offline_ai(monkeypatch):
    monkeypatch.setattr(settings, "ai_mode", "offline")
    return settings


@pytest.fixture()
def temp_data_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    return tmp_path


@pytest.fixture()
def isolated_workspaces():
    """Helper for multi-workspace tests: header dict + guaranteed cleanup of created workspaces."""
    import asyncio

    created: list[str] = []

    class _Helper:
        def headers(self, workspace_id: str) -> dict[str, str]:
            wid = workspace_id.strip()
            if wid not in created and wid != DEFAULT_TEST_WORKSPACE:
                created.append(wid)
            return {"X-Test-Workspace": wid}

    helper = _Helper()
    try:
        yield helper
    finally:
        if created:
            from workspaces import remove_workspace

            async def _cleanup() -> None:
                for wid in created:
                    try:
                        await remove_workspace(wid)
                    except Exception:
                        pass

            try:
                asyncio.run(_cleanup())
            except Exception:
                pass

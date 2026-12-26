"""Async SQLAlchemy plumbing bound to the active per-user workspace.

There is no shared application database: every workspace owns `payguard.db` inside its own
directory (see `workspaces.py`). `get_db` authenticates the caller via `require_workspace`,
opens a session on that workspace's engine, and commits on success / rolls back on error.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase

from auth import require_workspace
from workspaces import (
    WorkspaceContext,
    ensure_workspace_layer,
    open_session,
    require_workspace_ctx,
)


class Base(DeclarativeBase):
    pass


async def init_db() -> None:
    """Prepare the workspace root at API startup. Tenant databases are created lazily."""
    ensure_workspace_layer()


async def get_db(workspace: WorkspaceContext = Depends(require_workspace)) -> AsyncIterator[AsyncSession]:
    async with open_session(workspace) as session:
        yield session


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """Session for the workspace bound to the current ContextVar (scheduler jobs, watchers)."""
    workspace = require_workspace_ctx()
    async with open_session(workspace) as session:
        yield session


__all__ = ["Base", "init_db", "get_db", "session_scope"]

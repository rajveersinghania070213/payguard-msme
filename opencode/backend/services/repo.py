"""Repository helpers: reload cases/drafts with fully populated relationships."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from models import FollowUpDraft, IntegrationSync, InvoiceCase

_CASE_OPTIONS = (
    selectinload(InvoiceCase.supplier),
    selectinload(InvoiceCase.buyer),
    selectinload(InvoiceCase.documents),
    selectinload(InvoiceCase.match_reports),
    selectinload(InvoiceCase.disputes),
    selectinload(InvoiceCase.drafts),
    selectinload(InvoiceCase.thread_messages),
    selectinload(InvoiceCase.agent_runs),
)
_ALL_OPTIONS = _CASE_OPTIONS + (selectinload(InvoiceCase.agent_runs),)


async def load_case(session: AsyncSession, case_id: int) -> InvoiceCase | None:
    """Load a case with every relationship refreshed in the identity map."""
    stmt = (
        select(InvoiceCase)
        .where(InvoiceCase.id == case_id)
        .options(*_CASE_OPTIONS)
        .execution_options(populate_existing=True)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def load_case_by_no(session: AsyncSession, case_no: str) -> InvoiceCase | None:
    stmt = (
        select(InvoiceCase)
        .where(InvoiceCase.case_no == case_no)
        .options(*_CASE_OPTIONS)
        .execution_options(populate_existing=True)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def load_all_cases(session: AsyncSession) -> list[InvoiceCase]:
    stmt = (
        select(InvoiceCase)
        .order_by(InvoiceCase.id.asc())
        .options(*_CASE_OPTIONS)
        .execution_options(populate_existing=True)
    )
    return list((await session.execute(stmt)).scalars().all())


async def load_draft(session: AsyncSession, draft_id: str) -> FollowUpDraft | None:
    stmt = (
        select(FollowUpDraft)
        .where(FollowUpDraft.draft_id == draft_id)
        .execution_options(populate_existing=True)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def load_syncs(session: AsyncSession, case_id: int | None = None) -> list[IntegrationSync]:
    stmt = select(IntegrationSync).order_by(IntegrationSync.id.desc())
    if case_id is not None:
        stmt = stmt.where(IntegrationSync.case_id == case_id)
    return list((await session.execute(stmt)).scalars().all())

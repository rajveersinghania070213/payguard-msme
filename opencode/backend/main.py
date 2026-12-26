"""
PayGuard MSME — FastAPI backend.

AI-native, pre-due-date invoice verification, buyer-acceptance tracking and payment-prevention
SaaS for Indian MSME manufacturers supplying large corporates.

Run from `opencode/backend/`:
    uvicorn main:app --reload --port 8000
Docs: http://127.0.0.1:8000/docs

Guardrails
----------
1. ZERO LLM MATH   — every amount, GST computation, 3-way match check, MSMED §15 timeline and §16
                     interest figure is produced by deterministic Python (`agents/tools.py`).
2. STRICT HITL     — ADK agents can only QUEUE outbound drafts (`PENDING_APPROVAL`). The only
                     dispatch path is `POST /api/approvals/{draft_id}/approve` after explicit
                     supplier approval (comms MCP `approve_and_dispatch`, excluded from all agents).
"""
from __future__ import annotations

import asyncio
import logging
import re
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import Body, Depends, FastAPI, File, Form, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from agents.evidence import build_evidence_pack, render_evidence_pack_pdf
from auth import require_workspace
from config import settings
from database import get_db, init_db
from fixtures.loader import FIXTURE_IDS, load_fixture
from models import InvoiceCase
from schemas import (
    AccountingSyncRequest,
    AnalyzeReplyRequest,
    ApproveRequest,
    CreateCaseRequest,
    DraftFollowupRequest,
    FollowupScanRequest,
    ImapPollRequest,
    ImportCsvRequest,
    IngestRequest,
    OrchestrateRequest,
    RejectRequest,
    SeedRequest,
    TimelineSimulateRequest,
    WhatsappLinkRequest,
    normalize_date_str,
)
from services.accounting import import_csv_folder, sync_case_to_accounting, sync_dict
from services.approvals import approve_draft, list_pending_approvals, reject_draft
from services.cases import (
    add_uploaded_documents,
    create_blank_case,
    seed_all,
)
from services.csv_watcher import start_csv_watchers, stop_csv_watchers, watcher_status
from services.dashboard import activity_feed, build_dashboard, integrations_overview, simulate_timeline
from services.errors import BadRequestError, ConflictError, NotFoundError
from services.followup import draft_followup
from services.inbox import poll_imap_all_workspaces, sync_inbox_to_cases
from services.ingestion import ingest_case
from services.orchestrate import orchestrate
from services.replies import analyze_reply
from services.repo import load_all_cases, load_case, load_syncs
from services.serializers import case_card, case_detail, doc_dict, draft_dict
from workspaces import WorkspaceContext, current_workspace

log = logging.getLogger("payguard.api")

API_VERSION = "1.1.0"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    import asyncio

    await init_db()
    from agents.model_factory import ai_info

    info = ai_info()
    scheduler = None
    watcher_count = 0
    try:
        from scheduler import shutdown_scheduler, start_scheduler

        scheduler = start_scheduler()
        watcher_count = await start_csv_watchers(asyncio.get_running_loop())
    except Exception as exc:  # automation must never block API startup
        log.warning("Automation startup issue: %s", exc)
    log.info(
        "PayGuard MSME API ready — AI_MODE=%s provider=%s live=%s fast=%s reasoning=%s scheduler=%s csv_watchers=%d auth=%s",
        settings.ai_mode, info.get("provider"), info.get("live_ai_enabled"),
        info.get("fast_model"), info.get("reasoning_model"),
        bool(scheduler and scheduler.running), watcher_count,
        "supabase" if settings.supabase_auth_configured else "unconfigured",
    )
    try:
        yield
    finally:
        try:
            stop_csv_watchers()
        except Exception:
            pass
        try:
            shutdown_scheduler()
        except Exception:
            pass


app = FastAPI(
    title="PayGuard MSME API",
    version=API_VERSION,
    description=(
        "Pre-due-date invoice verification, buyer-acceptance tracking and payment-prevention for "
        "Indian MSME suppliers. Google ADK agents + FastMCP comms/accounting servers + deterministic "
        "MSMED Act §15/§16 and §43B(h) engines. Every outbound draft requires supplier HITL approval."
    ),
    lifespan=lifespan,
)

_origins = settings.cors_origin_list or ["http://localhost:3000"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if "*" in _origins else _origins,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials="*" not in _origins,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


# ──────────────────────────────────────────────────────────────────────
# Error handlers
# ──────────────────────────────────────────────────────────────────────
@app.exception_handler(NotFoundError)
async def _handle_not_found(_request: Request, exc: NotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc), "error": "not_found"})


@app.exception_handler(ConflictError)
async def _handle_conflict(_request: Request, exc: ConflictError) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": str(exc), "error": "conflict"})


@app.exception_handler(BadRequestError)
async def _handle_bad_request(_request: Request, exc: BadRequestError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc), "error": "bad_request"})


# ──────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────
async def _case_or_404(session: AsyncSession, case_id: int) -> InvoiceCase:
    case = await load_case(session, case_id)
    if case is None:
        raise NotFoundError(f"Case {case_id} not found")
    return case


def _parse_live(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    s = str(value).strip().lower()
    if s in ("", "auto"):
        return None
    if s in ("1", "true", "yes", "live", "on"):
        return True
    if s in ("0", "false", "no", "offline", "off"):
        return False
    return None


def _safe_name(value: str | None) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value or "case").strip("_") or "case"


def _draft_payload(row: Any, case: InvoiceCase | None = None) -> dict[str, Any] | None:
    if row is None:
        return None
    if isinstance(row, dict):
        return row
    return draft_dict(row, case=case)


# ──────────────────────────────────────────────────────────────────────
# Root / health / meta
# ──────────────────────────────────────────────────────────────────────
@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    return RedirectResponse(url="/docs")


@app.get("/health", include_in_schema=False)
@app.get("/api/health", tags=["system"])
async def health() -> dict[str, Any]:
    from agents.model_factory import ai_info

    return {
        "status": "ok",
        "app": "PayGuard MSME API",
        "version": API_VERSION,
        "date": date.today().isoformat(),
        "ai": ai_info(),
        "statutory": {
            "msme_cap_days": settings.msme_statutory_cap_days,
            "msme_no_agreement_days": settings.msme_default_days_no_agreement,
            "rbi_bank_rate_pct": float(settings.rbi_bank_rate),
            "interest_multiple": 3,
        },
    }


@app.get("/api/fixtures", tags=["system"])
async def fixtures(_ws: WorkspaceContext = Depends(require_workspace)) -> dict[str, Any]:
    """Demo scenario catalog (recommended starting points for loading sample fixtures on demand)."""
    today = date.today()
    out: list[dict[str, Any]] = []
    for fid in FIXTURE_IDS:
        f = load_fixture(fid, today=today)
        out.append({
            "id": fid,
            "title": f.get("title"),
            "story": f.get("story"),
            "case_no": f["case"].get("case_no"),
            "invoice_number": f["case"].get("invoice_number"),
            "po_number": f["case"].get("po_number"),
            "supplier_name": f["supplier"].get("name"),
            "buyer_name": f["buyer"].get("name"),
            "expected": f.get("expected") or {},
        })
    return {"today": today.isoformat(), "fixtures": out}


@app.get("/api/workspace", tags=["workspace"])
async def workspace_endpoint(
    workspace: WorkspaceContext = Depends(require_workspace),
    session: AsyncSession = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Identity + isolated workspace metadata for the signed-in user.

    Each Supabase user gets a brand-new, empty workspace keyed by their user id. The Telegram code
    lets a private chat be linked to this workspace via `/start <code>`.
    """
    cases = await load_all_cases(session)
    info = workspace.public_dict()
    info.update({
        "case_count": len(cases),
        "is_empty": len(cases) == 0,
        "telegram_start": f"/start {workspace.token}",
        "telegram_bot_configured": bool(settings.telegram_bot_token),
        "csv_inbox_folder": workspace.accounting_csv_dir.name,
    })
    return {"workspace": info}


# ──────────────────────────────────────────────────────────────────────
# Dashboard / activity
# ──────────────────────────────────────────────────────────────────────
@app.get("/api/dashboard", tags=["dashboard"])
async def dashboard(session: AsyncSession = Depends(get_db, scope="function")) -> dict[str, Any]:
    return await build_dashboard(session)


@app.get("/api/activity", tags=["dashboard"])
async def activity(limit: int = Query(60, ge=1, le=200), session: AsyncSession = Depends(get_db, scope="function")) -> dict[str, Any]:
    return {"activity": await activity_feed(session, limit)}


# ──────────────────────────────────────────────────────────────────────
# Seeding / cases
# ──────────────────────────────────────────────────────────────────────
@app.post("/api/seed", tags=["cases"])
async def seed_endpoint(
    req: SeedRequest | None = Body(default=None),
    session: AsyncSession = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Load the golden demo fixtures (clean_flow, mismatch_case, missing_grn_dispute) and optionally ingest them."""
    body = req or SeedRequest()
    await seed_all(
        session,
        reset=body.reset,
        ingest=body.ingest,
        live_ingest=body.live,
        fixture_ids=body.fixture_ids,
    )
    cases = await load_all_cases(session)
    return {
        "seeded": [case_card(c) for c in cases],
        "dashboard": await build_dashboard(session),
    }


@app.get("/api/cases", tags=["cases"])
async def list_cases(session: AsyncSession = Depends(get_db, scope="function")) -> dict[str, Any]:
    today = date.today()
    cases = await load_all_cases(session)
    return {"today": today.isoformat(), "cases": [case_card(c, today) for c in cases]}


@app.post("/api/cases", status_code=201, tags=["cases"])
async def create_case(req: CreateCaseRequest, session: AsyncSession = Depends(get_db, scope="function")) -> dict[str, Any]:
    case = await create_blank_case(
        session,
        supplier=req.supplier,
        buyer=req.buyer,
        case_no=req.case_no,
        invoice_number=req.invoice_number,
        po_number=req.po_number,
        credit_days=req.credit_days,
        has_written_agreement=req.has_written_agreement,
    )
    await session.flush()
    case = await _case_or_404(session, case.id)
    return {"case": case_detail(case)}


@app.get("/api/cases/{case_id}", tags=["cases"])
async def get_case(case_id: int, session: AsyncSession = Depends(get_db, scope="function")) -> dict[str, Any]:
    case = await _case_or_404(session, case_id)
    return case_detail(case)


@app.post("/api/cases/{case_id}/upload", tags=["cases"])
async def upload_documents(
    case_id: int,
    files: list[UploadFile] = File(..., description="PO, delivery challan/GRN, E-way bill and/or tax invoice"),
    doc_type: str | None = Form(None, description="Optional canonical type when uploading a single file"),
    ingest: bool = Form(True, description="Run document ingestion + 3-way match firewall immediately"),
    live: str | None = Form(None, description="true | false | auto"),
    session: AsyncSession = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Upload one or more documents for a case, optionally re-running the ingestion pipeline + firewall."""
    case = await _case_or_404(session, case_id)
    uploads: list[dict[str, Any]] = []
    for f in files:
        content = await f.read()
        uploads.append({
            "file_name": f.filename or "document.txt",
            "content": content,
            "mime_type": f.content_type or "application/octet-stream",
            "doc_type": doc_type if (doc_type and len(files) == 1) else None,
        })
    created = await add_uploaded_documents(session, case, uploads)
    await session.flush()

    case = await _case_or_404(session, case_id)
    result: dict[str, Any] = {
        "uploaded": [doc_dict(d) for d in created],
        "ingested": False,
        "ingest": None,
    }
    if ingest and case.documents:
        try:
            ingest_out = await ingest_case(session, case, live_override=_parse_live(live), source="upload")
            result["ingested"] = True
            result["ingest"] = ingest_out
        except BadRequestError as exc:
            result["ingest_error"] = str(exc)
    case = await _case_or_404(session, case_id)
    result["case"] = case_detail(case)
    return result


@app.post("/api/cases/{case_id}/ingest", tags=["cases"])
async def ingest_endpoint(
    case_id: int,
    req: IngestRequest | None = Body(default=None),
    session: AsyncSession = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Re-run DocIngestionPipeline (Gemini multimodal extraction when live, deterministic fallback offline) + firewall."""
    case = await _case_or_404(session, case_id)
    out = await ingest_case(
        session,
        case,
        live_override=(req.live if req else None),
        requested=(req.note or "") if req else "",
        source="api",
    )
    case = await _case_or_404(session, case_id)
    return {**out, "case": case_detail(case)}


# ──────────────────────────────────────────────────────────────────────
# Buyer replies / dispute detection
# ──────────────────────────────────────────────────────────────────────
@app.post("/api/cases/{case_id}/analyze-reply", tags=["agents"])
async def analyze_reply_endpoint(
    case_id: int,
    req: AnalyzeReplyRequest | None = Body(default=None),
    live: bool | None = Query(None, description="Force live/offline agent execution"),
    session: AsyncSession = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """
    Triage buyer replies (Email/WhatsApp) for acceptance facts and silent disputes.

    Optionally adds a new inbound message first. May queue an evidence-backed clarification draft —
    always as PENDING_APPROVAL (never sent without supplier approval).
    """
    case = await _case_or_404(session, case_id)
    out = await analyze_reply(session, case, req or AnalyzeReplyRequest(), live_override=live)
    case = await _case_or_404(session, case_id)
    draft_row = out.pop("draft", None)
    new_rows = out.pop("new_drafts", None) or []
    out["draft"] = _draft_payload(draft_row, case)
    out["new_drafts"] = [draft_dict(r, case=case) for r in new_rows]
    out["case"] = case_detail(case)
    return out


# ──────────────────────────────────────────────────────────────────────
# Follow-up drafting
# ──────────────────────────────────────────────────────────────────────
@app.post("/api/cases/{case_id}/draft-followup", tags=["agents"])
async def draft_followup_endpoint(
    case_id: int,
    req: DraftFollowupRequest | None = Body(default=None),
    live: bool | None = Query(None, description="Force live/offline agent execution"),
    session: AsyncSession = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Draft a milestone-aware follow-up / clarification into the HITL approval queue (PENDING_APPROVAL)."""
    case = await _case_or_404(session, case_id)
    out = await draft_followup(session, case, req or DraftFollowupRequest(), live_override=live)
    case = await _case_or_404(session, case_id)
    draft_row = out.pop("draft", None)
    out["draft"] = _draft_payload(draft_row, case)
    out["case"] = case_detail(case)
    return out


# ──────────────────────────────────────────────────────────────────────
# Evidence pack (TReDS / MSME ODR)
# ──────────────────────────────────────────────────────────────────────
@app.get("/api/cases/{case_id}/evidence-pack", tags=["evidence"])
async def evidence_pack_endpoint(
    case_id: int,
    format: str = Query("json", description="json | pdf"),
    download: bool = Query(False, description="Send as an attachment"),
    session: AsyncSession = Depends(get_db, scope="function"),
) -> Response:
    """Compile the pre-litigation evidence dossier (TReDS / MSMED Samadhaan / MSME ODR) as JSON or PDF."""
    case = await _case_or_404(session, case_id)
    pack = build_evidence_pack(case_detail(case))
    fmt = (format or "json").strip().lower()
    stem = f"PayGuard_Evidence_{_safe_name(case.case_no)}"
    if fmt in ("pdf", "application/pdf"):
        pdf = render_evidence_pack_pdf(pack)
        return Response(
            content=pdf,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{stem}.pdf"'},
        )
    if fmt not in ("json", "application/json"):
        raise BadRequestError("format must be 'json' or 'pdf'")
    headers = {"Content-Disposition": f'attachment; filename="{stem}.json"'} if download else None
    return JSONResponse(content=pack, headers=headers)


# ──────────────────────────────────────────────────────────────────────
# HITL approval queue (the ONLY dispatch path)
# ──────────────────────────────────────────────────────────────────────
@app.get("/api/approvals", tags=["approvals"])
async def approvals_endpoint(
    status: str = Query("PENDING_APPROVAL", description="PENDING_APPROVAL | SENT | REJECTED | ALL"),
    session: AsyncSession = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    st = (status or "PENDING_APPROVAL").upper()
    if st == "PENDING_APPROVAL":
        return {"status": st, "approvals": await list_pending_approvals(session)}
    cases = await load_all_cases(session)
    rows: list[dict[str, Any]] = []
    for c in cases:
        for d in c.drafts:
            if st in ("ALL", "*") or d.status == st:
                rows.append(draft_dict(d, case=c))
    rows.sort(key=lambda r: (r.get("created_at") or "", r.get("id") or 0), reverse=True)
    return {"status": st, "approvals": rows}


@app.post("/api/approvals/{draft_id}/approve", tags=["approvals"])
async def approve_endpoint(
    draft_id: str,
    req: ApproveRequest | None = Body(default=None),
    session: AsyncSession = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """
    Supplier clicks Approve: applies optional human edits and dispatches via the comms MCP server.

    404 for unknown drafts; 409 if the draft is not PENDING_APPROVAL (already sent / rejected).
    """
    res = await approve_draft(session, draft_id, req or ApproveRequest())
    case_id = res["draft"].get("case_id")
    case = await load_case(session, case_id) if case_id else None
    res["case"] = case_detail(case) if case is not None else None
    res["message"] = (
        f"Draft {draft_id} approved and dispatched via {res['draft'].get('channel')} to {res['draft'].get('recipient')}."
    )
    return res


@app.post("/api/approvals/{draft_id}/reject", tags=["approvals"])
async def reject_endpoint(
    draft_id: str,
    req: RejectRequest | None = Body(default=None),
    session: AsyncSession = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Supplier rejects a queued draft — it is marked REJECTED and can never be dispatched."""
    res = await reject_draft(session, draft_id, req or RejectRequest())
    case_id = res["draft"].get("case_id")
    case = await load_case(session, case_id) if case_id else None
    res["case"] = case_detail(case) if case is not None else None
    res["message"] = f"Draft {draft_id} rejected."
    return res


# ──────────────────────────────────────────────────────────────────────
# Root agent orchestration
# ──────────────────────────────────────────────────────────────────────
@app.post("/api/orchestrate", tags=["agents"])
async def orchestrate_endpoint(
    req: OrchestrateRequest,
    session: AsyncSession = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """
    Route any supplier event ("buyer replied quality issue", "draft a pre-due reminder", ...) through
    PayGuardRootAgent (ADK) when live, or the deterministic keyword router offline; then reconcile.
    """
    await _case_or_404(session, req.case_id)
    case = await load_case(session, req.case_id)
    assert case is not None
    out = await orchestrate(session, case, req.event, req.payload)
    case = await _case_or_404(session, req.case_id)
    return {**out, "case": case_detail(case)}


# ──────────────────────────────────────────────────────────────────────
# MSMED timeline simulator (pure deterministic)
# ──────────────────────────────────────────────────────────────────────
@app.post("/api/timeline/simulate", tags=["statutory"])
async def timeline_simulate_endpoint(
    req: TimelineSimulateRequest,
    _ws: WorkspaceContext = Depends(require_workspace),
) -> dict[str, Any]:
    return await simulate_timeline(req)


# ──────────────────────────────────────────────────────────────────────
# Integrations (mock comms + accounting MCP servers)
# ──────────────────────────────────────────────────────────────────────
@app.get("/api/integrations", tags=["integrations"])
async def integrations_endpoint(session: AsyncSession = Depends(get_db, scope="function")) -> dict[str, Any]:
    return await integrations_overview(session)


@app.post("/api/integrations/sync/{case_id}", tags=["integrations"])
async def accounting_sync_endpoint(
    case_id: int,
    req: AccountingSyncRequest | None = Body(default=None),
    session: AsyncSession = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Push the invoice to the mock Tally Prime / Zoho Books MCP connector (idempotent per provider)."""
    case = await _case_or_404(session, case_id)
    body = req or AccountingSyncRequest()
    out = await sync_case_to_accounting(session, case, body.provider)
    case = await _case_or_404(session, case_id)
    syncs = await load_syncs(session, case_id)
    return {
        "result": out["result"],
        "new_rows": out["new_rows"],
        "syncs": [sync_dict(r) for r in syncs],
        "case": case_detail(case),
    }


# ──────────────────────────────────────────────────────────────────────
# Zero-cost edition: WhatsApp wa.me links, Telegram bot webhook, automation
# ──────────────────────────────────────────────────────────────────────
@app.post("/api/whatsapp/link", tags=["integrations"])
async def whatsapp_link_endpoint(
    req: WhatsappLinkRequest,
    _ws: WorkspaceContext = Depends(require_workspace),
) -> dict[str, Any]:
    """Build a free `https://wa.me/91...?text=...` click-to-chat link (from a draft or raw phone/message)."""
    from agents.tools import generate_whatsapp_deeplink
    from mcp_servers import store

    phone = (req.phone or "").strip()
    message = req.message or ""
    draft_id = (req.draft_id or "").strip() or None
    draft_rec = None
    if draft_id:
        draft_rec = store.get_draft(draft_id)
        if draft_rec is None:
            raise NotFoundError(f"Unknown draft_id '{draft_id}'")
        phone = phone or str(draft_rec.get("recipient") or "")
        if not message:
            message = str(draft_rec.get("body") or "")
    if not phone:
        raise BadRequestError("phone (or draft_id with a WhatsApp recipient) is required")
    try:
        url = generate_whatsapp_deeplink(phone, message)
    except ValueError as exc:
        raise BadRequestError(str(exc)) from exc
    digits = re.sub(r"[^0-9]", "", phone)
    return {
        "ok": True,
        "url": url,
        "whatsapp_url": url,
        "phone": digits,
        "draft_id": draft_id,
        "channel": "WHATSAPP",
        "provider": "wa.me",
        "delivery_mode": "wa_me_deeplink",
        "cost": "free",
        "note": "Opens WhatsApp with the message pre-filled — the supplier taps Send from their own number.",
    }


@app.post("/api/telegram/webhook", tags=["integrations"])
async def telegram_webhook_endpoint(request: Request) -> dict[str, Any]:
    """
    Telegram Bot API webhook (called by Telegram, not a signed-in browser). Validates
    `X-Telegram-Bot-Api-Secret-Token` (when configured) and the chat allowlist, resolves the
    target workspace from the callback token / chat binding / owning draft, then handles 1-click
    HITL `approve/reject` callbacks, document uploads and voice notes inside that workspace only.
    """
    from mcp_servers import telegram
    from services.telegram_bot import dispatch_telegram_update

    header = request.headers.get("X-Telegram-Bot-Api-Secret-Token") or request.headers.get(
        "x-telegram-bot-api-secret-token"
    )
    if not telegram.webhook_secret_ok(header):
        return JSONResponse(status_code=401, content={"ok": False, "detail": "invalid webhook secret"})
    try:
        update = await request.json()
    except Exception as exc:
        raise BadRequestError("Invalid JSON Telegram update") from exc
    if not isinstance(update, dict):
        raise BadRequestError("Telegram update must be a JSON object")
    result = await dispatch_telegram_update(update)
    return {"ok": True, "result": result}


@app.post("/api/telegram/poll", tags=["integrations"])
async def telegram_poll_endpoint(
    payload: dict[str, Any] | None = Body(default=None),
    _ws: WorkspaceContext = Depends(require_workspace),
) -> dict[str, Any]:
    """Local-dev helper: pull pending updates with getUpdates and route each one to its workspace.

    Tracks the last confirmed offset in-process (Telegram confirms updates with update_id < offset),
    so repeated polls never replay an already-handled approval. Advance the offset ONLY after the
    batch has been processed: a crash mid-batch retries those updates instead of losing them.
    """
    from mcp_servers import telegram
    from services.telegram_bot import dispatch_telegram_update

    if not settings.telegram_bot_token:
        return {"ok": False, "configured": False, "count": 0, "processed": []}
    body = payload or {}
    raw_offset = body.get("offset")
    if raw_offset is None:
        raw_offset = telegram.get_poll_offset()
    try:
        offset = int(raw_offset) if raw_offset is not None else None
    except (TypeError, ValueError) as exc:
        raise BadRequestError("offset must be an integer Telegram update_id") from exc
    updates = await asyncio.to_thread(telegram.get_updates, offset, timeout=0)
    processed: list[dict[str, Any]] = []
    max_update_id: int | None = None
    for update in updates:
        if isinstance(update, dict):
            try:
                uid = int(update.get("update_id"))
                max_update_id = uid if max_update_id is None else max(max_update_id, uid)
            except (TypeError, ValueError):
                pass
        try:
            processed.append(await dispatch_telegram_update(update))
        except Exception as exc:  # keep processing the rest of the batch
            log.warning("Telegram update processing failed: %s", exc)
            processed.append({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
    next_offset = (max_update_id + 1) if max_update_id is not None else offset
    if next_offset is not None:
        telegram.set_poll_offset(next_offset)
    return {
        "ok": True,
        "configured": True,
        "count": len(updates),
        "processed": processed,
        "offset": telegram.get_poll_offset(),
    }


@app.get("/api/automation/status", tags=["automation"])
async def automation_status_endpoint(workspace: WorkspaceContext = Depends(require_workspace)) -> dict[str, Any]:
    """APScheduler status, this workspace's CSV inbox + Telegram code, and configured integrations."""
    from scheduler import scheduler_status

    out = scheduler_status()
    out["integrations"] = {
        "smtp_configured": bool(settings.smtp_configured),
        "imap_configured": bool(settings.imap_configured),
        "telegram_configured": bool(settings.telegram_configured),
        "tally_enabled": bool(settings.tally_enabled),
        "csv_watcher_enabled": bool(settings.csv_watcher_enabled),
        "ai_mode": settings.ai_mode,
        "ai_provider": settings.ai_provider,
    }
    out["workspace"] = workspace.public_dict()
    out["csv_inbox"] = str(workspace.accounting_csv_dir)
    out["csv_watcher"] = watcher_status(workspace)
    out["telegram"] = {
        "routing_code": workspace.token,
        "start_command": f"/start {workspace.token}",
        "bot_configured": bool(settings.telegram_bot_token),
        "hitl_buttons": True,
    }
    return out


@app.post("/api/automation/followups/scan", tags=["automation"])
@app.post("/api/automation/followup-scan", tags=["automation"], include_in_schema=False)
async def followup_scan_endpoint(
    req: FollowupScanRequest | None = Body(default=None),
    session: AsyncSession = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """
    Run the MSMED cadence scan now: Day 7 / 25 / 38 / 43 after acceptance → queue milestone drafts
    (PENDING_APPROVAL only, strict HITL) and push Telegram approval cards when configured.
    """
    from services.automation import run_followup_scan

    body = req or FollowupScanRequest()
    today: date | None = None
    if body.today:
        iso = normalize_date_str(body.today)
        if not iso:
            raise BadRequestError("today must be a valid date (YYYY-MM-DD or DD-MM-YYYY)")
        today = date.fromisoformat(iso)
    return await run_followup_scan(
        session,
        today=today,
        milestone=body.milestone,
        days=body.days,
        live_override=body.live,
        notify_telegram=body.notify_telegram,
        force=body.force,
    )


@app.post("/api/automation/imap/poll", tags=["automation"])
@app.post("/api/automation/imap-poll", tags=["automation"], include_in_schema=False)
async def imap_poll_endpoint(
    req: ImapPollRequest | None = Body(default=None),
    session: AsyncSession = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Fetch unread buyer replies via IMAP (free app password) and triage them.

    • Injected `messages` are processed strictly inside the caller's workspace (tests / manual replay).
    • Real IMAP polling fetches unread mail once and routes each message to the one workspace whose
      case matches it (never cross-tenant), marking unmatched mail seen so it cannot starve the poll.
    """
    body = req or ImapPollRequest()
    if body.messages is None:
        out = await poll_imap_all_workspaces(
            limit=body.limit,
            unread_only=body.unread_only,
            mark_seen=body.mark_seen,
            live_override=body.live,
        )
        caller = current_workspace()
        if caller is not None:
            out["requested_from_workspace"] = caller.id
        return out
    return await sync_inbox_to_cases(
        session,
        messages=body.messages,
        limit=body.limit,
        unread_only=body.unread_only,
        mark_seen=body.mark_seen,
        live_override=body.live,
    )


@app.post("/api/integrations/accounting/import-csv", tags=["integrations"])
async def accounting_import_csv_endpoint(
    req: ImportCsvRequest | None = Body(default=None),
    workspace: WorkspaceContext = Depends(require_workspace),
    session: AsyncSession = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Import CSV sales-register files from this workspace's private accounting inbox and sync
    matched cases. An explicit `directory` is accepted only if it stays inside that inbox."""
    body = req or ImportCsvRequest()
    inbox = workspace.accounting_csv_dir.resolve()
    target = str(inbox)
    if body.directory:
        try:
            candidate = Path(body.directory)
            candidate = candidate.resolve() if candidate.is_absolute() else (inbox / candidate).resolve()
        except Exception as exc:
            raise BadRequestError("Invalid accounting inbox directory") from exc
        if candidate != inbox and inbox not in candidate.parents:
            raise BadRequestError(
                "directory must be inside this workspace's accounting inbox "
                "(CSV files are isolated per workspace)"
            )
        target = str(candidate)
    out = await import_csv_folder(session, target)
    syncs = await load_syncs(session)
    out["ledger"] = {
        "synced_total": len(syncs),
        "by_provider": {
            p: sum(1 for r in syncs if r.provider == p) for p in ("tally_prime", "zoho_books")
        },
    }
    return out


__all__ = ["app"]

"""Document ingestion service: DocIngestionPipeline (ADK) + deterministic fallback & reconciliation."""
from __future__ import annotations

import copy
import logging
from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from agents.ingestion_pipeline import (
    ingestion_event_message,
    ingestion_pipeline,
    parse_documents_into_state,
    run_match_into_state,
)
from agents.runtime import run_agent
from config import settings
from models import InvoiceCase
from services.errors import BadRequestError
from services.reconcile import apply_parsed_documents, persist_match_result, record_run, sync_store_threads
from services.serializers import buyer_dict, supplier_dict

log = logging.getLogger("payguard.services.ingestion")


def raw_docs_for_state(case: InvoiceCase) -> list[dict[str, Any]]:
    docs = sorted(case.documents, key=lambda d: d.id or 0)
    return [
        {
            "doc_id": d.id,
            "doc_type": d.doc_type or "AUTO",
            "file_name": d.file_name,
            "raw_text": d.raw_text,
            "file_path": d.file_path,
            "mime_type": d.mime_type,
        }
        for d in docs
    ]


def can_run_live(live_override: bool | None) -> bool:
    if settings.ai_mode == "offline":
        return False
    if live_override is False:
        return False
    return bool(settings.live_ai_enabled)


async def ingest_case(
    session: AsyncSession,
    case: InvoiceCase,
    *,
    today: date | None = None,
    requested: str = "",
    live_override: bool | None = None,
    source: str = "api",
) -> dict[str, Any]:
    """
    Parse attached documents and run the deterministic 3-way match firewall.

    Live path : ADK SequentialAgent (DocParserAgent → ThreeWayMatchAgent) with Gemini extraction.
    Fallback  : deterministic label parser + Python firewall (also used when PAYGUARD_AI_MODE=offline).
    Either way the verdict is recomputed by the deterministic Python engine from the parsed JSON.
    """
    raw_docs = raw_docs_for_state(case)
    if not raw_docs:
        raise BadRequestError(
            "No documents attached to this case — upload the PO, delivery challan/GRN, E-way Bill and tax invoice first"
        )
    supplier = supplier_dict(case.supplier)
    buyer = buyer_dict(case.buyer)
    seed = {
        "case_id": str(case.id),
        "case_no": case.case_no,
        "supplier": supplier,
        "buyer": buyer,
        "raw_documents": raw_docs,
    }
    live = can_run_live(live_override)
    from agents.model_factory import model_label as _model_label

    model_label = _model_label("fast", live=live)
    res: dict[str, Any] = {}
    state: dict[str, Any] | None = None
    error_note: str | None = None

    if live:
        try:
            event_ctx = {
                "case_no": case.case_no,
                "supplier": supplier,
                "buyer": buyer,
                "invoice_number": case.invoice_number,
                "raw_document_count": len(raw_docs),
            }
            res = await run_agent(
                ingestion_pipeline,
                ingestion_event_message(event_ctx, requested),
                state=seed,
                app_name="payguard-ingest",
            )
            state = res.get("state") or {}
        except Exception as exc:  # transient failures already retried inside run_agent
            log.warning("DocIngestionPipeline live run failed (%s); falling back to deterministic engine", exc)
            error_note = f"{type(exc).__name__}: {str(exc)[:240]}"
            state = None

    if state is None:
        mode = "deterministic"
        state = copy.deepcopy(seed)
        parse_documents_into_state(state, offline=True)
        run_match_into_state(state)
        res = {"final_text": "", "tool_calls": [], "latency_ms": 0}
    else:
        mode = "live"
        parsed_existing = state.get("parsed_docs")
        if not isinstance(parsed_existing, dict) or not any(
            parsed_existing.get(k) for k in ("po", "challan", "eway_bill", "invoice")
        ):
            parse_documents_into_state(state)
        # Deterministic reconciliation — verdict is always produced by the Python engine from parsed JSON.
        run_match_into_state(state)

    parsed_docs = state["parsed_docs"]
    report = state["match_report"]

    apply_parsed_documents(case, parsed_docs)
    mr = persist_match_result(session, case, parsed_docs, report, today=today)
    sync_store_threads(session, case)
    await session.flush()

    blockers = [b.get("code") for b in (report.get("blockers") or [])]
    meta_docs = (parsed_docs.get("meta") or {}).get("documents") or []
    parse_methods = [
        {
            "file_name": m.get("file_name"),
            "doc_type": m.get("doc_type"),
            "method": m.get("method"),
            "error": m.get("error"),
        }
        for m in meta_docs
    ]
    latency_ms = int(res.get("latency_ms") or 0)
    tool_names = [c.get("name") for c in (res.get("tool_calls") or [])]
    final_text = (res.get("final_text") or "")[:800]

    record_run(
        session,
        case.id,
        agent_name="DocIngestionPipeline",
        action="ingest",
        status="OK",
        model=model_label,
        latency_ms=latency_ms,
        summary=report.get("summary") or "",
        details={
            "verdict": report.get("verdict"),
            "blocker_codes": blockers,
            "warning_count": len(report.get("warnings") or []),
            "counts": report.get("counts"),
            "mode": mode,
            "tool_calls": tool_names,
            "parse_methods": parse_methods,
            "final_text": final_text,
            "source": source,
            "error": error_note,
            "match_report_id": mr.id,
        },
    )
    await session.flush()
    return {
        "verdict": report.get("verdict"),
        "summary": report.get("summary"),
        "blocker_codes": blockers,
        "warnings": report.get("warnings") or [],
        "counts": report.get("counts"),
        "mode": mode,
        "model": model_label,
        "latency_ms": latency_ms,
        "tool_calls": tool_names,
        "parse_methods": parse_methods,
        "final_text": final_text,
        "error": error_note,
        "match_report_id": mr.id,
    }


__all__ = ["ingest_case", "raw_docs_for_state", "can_run_live"]

"""
DocIngestionPipeline — Google ADK `SequentialAgent`:
    DocParserAgent (LlmAgent + google-genai multimodal tool)
        → ThreeWayMatchAgent (LlmAgent + deterministic Python tool)

State written:
    session.state["parsed_docs"]   — strict Pydantic JSON for PO / Challan / E-Way Bill / Invoice
    session.state["match_report"]  — deterministic 3-way match verdict & checks

The LLM only orchestrates the tool calls; all extraction schemas and all arithmetic are deterministic.
After-agent callbacks guarantee the state invariants even if a model skips a tool call.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from google.adk.agents import LlmAgent, SequentialAgent
from google.adk.tools import ToolContext

from config import settings
from agents.parsing import parse_document_multimodal
from agents.runtime import adk_model
from agents.tools import run_three_way_match

log = logging.getLogger("payguard.ingestion")

_CANON_BY_DOCTYPE = {
    "PO": "PO",
    "CHALLAN_GRN": "CHALLAN",
    "CHALLAN": "CHALLAN",
    "EWAY_BILL": "EWAY_BILL",
    "TAX_INVOICE": "TAX_INVOICE",
    "INVOICE": "TAX_INVOICE",
}
_KEY_BY_CANON = {"PO": "po", "CHALLAN": "challan", "EWAY_BILL": "eway_bill", "TAX_INVOICE": "invoice"}


# ──────────────────────────────────────────────────────────────────────
# Deterministic state helpers (also invoked by after-agent callbacks)
# ──────────────────────────────────────────────────────────────────────
def _parse_one(doc: dict[str, Any], force_offline: bool = False) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any] | None]:
    """Worker: returns (updated meta_entry, {key: parsed} or None, error info)."""
    doc_type = str(doc.get("doc_type") or "AUTO").upper()
    canon = _CANON_BY_DOCTYPE.get(doc_type, "AUTO")
    meta_entry: dict[str, Any] = {
        "doc_id": doc.get("doc_id"),
        "file_name": doc.get("file_name"),
        "declared_type": doc_type,
    }
    try:
        res = parse_document_multimodal(
            canon,
            raw_text=doc.get("raw_text"),
            file_path=doc.get("file_path"),
            mime_type=doc.get("mime_type"),
            file_name=doc.get("file_name"),
            offline=force_offline,
        )
        key = _KEY_BY_CANON[res["doc_type"]]
        meta_entry.update({
            "doc_type": res["doc_type"], "key": key, "method": res["method"],
            "confidence": res["confidence"], "warnings": res.get("warnings", []),
        })
        return meta_entry, {key: res["parsed"]}, None
    except Exception as exc:  # keep pipeline resilient; a missing doc becomes a match blocker
        log.warning("Document parse failed (%s): %s", doc.get("file_name"), exc)
        meta_entry.update({"error": f"{type(exc).__name__}: {exc}", "doc_type": None, "key": None})
        return meta_entry, None, {"file_name": doc.get("file_name"), "error": f"{type(exc).__name__}: {exc}"}


def parse_documents_into_state(state: dict[str, Any], *, offline: bool = False) -> dict[str, Any]:
    """Parse all raw documents in state['raw_documents'] → state['parsed_docs']."""
    raw_docs: list[dict[str, Any]] = list(state.get("raw_documents") or [])
    parsed: dict[str, Any] = {
        "po": None, "challan": None, "eway_bill": None, "invoice": None,
        "meta": {"documents": [], "parser": "DocParserAgent"},
    }
    results: list[tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any] | None]]
    if len(raw_docs) > 1 and settings.live_ai_enabled and settings.ai_mode != "offline" and not offline:
        # Multimodal Gemini extraction is I/O-bound — parse documents concurrently to cut latency
        with ThreadPoolExecutor(max_workers=min(4, len(raw_docs))) as pool:
            results = list(pool.map(_parse_one, raw_docs))
    else:
        results = [_parse_one(doc, force_offline=offline) for doc in raw_docs]
    for meta_entry, values, _err in results:
        if values:
            parsed.update(values)
        parsed["meta"]["documents"].append(meta_entry)
    state["parsed_docs"] = parsed
    return parsed


def run_match_into_state(state: dict[str, Any]) -> dict[str, Any]:
    """Run the deterministic 3-way match on state['parsed_docs'] → state['match_report']."""
    parsed = state.get("parsed_docs") or {}
    report = run_three_way_match(
        parsed.get("po"),
        parsed.get("challan"),
        parsed.get("invoice"),
        parsed.get("eway_bill"),
        supplier=state.get("supplier") or {},
        buyer=state.get("buyer") or {},
    )
    state["match_report"] = report
    return report


# ──────────────────────────────────────────────────────────────────────
# ADK FunctionTools (thin wrappers around deterministic helpers)
# ──────────────────────────────────────────────────────────────────────
def parse_case_documents(tool_context: ToolContext) -> dict:
    """
    Parse every raw document in session.state['raw_documents'] (PO, delivery challan/GRN,
    e-way bill, tax invoice) with multimodal Gemini structured extraction into strict Pydantic
    JSON stored at session.state['parsed_docs']. Call this exactly once.
    """
    parsed = parse_documents_into_state(tool_context.state)
    docs = parsed["meta"]["documents"]
    return {
        "parsed_count": sum(1 for d in docs if d.get("key")),
        "documents": [
            {"file_name": d.get("file_name"), "doc_type": d.get("doc_type"), "method": d.get("method"),
             "error": d.get("error")}
            for d in docs
        ],
        "keys": [k for k in ("po", "challan", "eway_bill", "invoice") if parsed.get(k)],
        "stored_in": "session.state['parsed_docs']",
    }


def run_match_for_case(tool_context: ToolContext) -> dict:
    """
    Execute the deterministic Python 3-way match (GSTIN, HSN, quantity chain, unit rate, GST tax math,
    signed GRN, E-way bill, Udyam) on session.state['parsed_docs'] and write the MatchReport to
    session.state['match_report']. Call this exactly once. Never compute any figures yourself.
    """
    report = run_match_into_state(tool_context.state)
    return {
        "verdict": report["verdict"],
        "summary": report["summary"],
        "blocker_codes": [b["code"] for b in report["blockers"]],
        "counts": report["counts"],
        "stored_in": "session.state['match_report']",
    }


# ──────────────────────────────────────────────────────────────────────
# after-agent callbacks: enforce state invariants regardless of model behaviour
# ──────────────────────────────────────────────────────────────────────
def _ensure_parsed_docs(callback_context: Any) -> None:
    if not callback_context.state.get("parsed_docs"):
        parse_documents_into_state(callback_context.state)
    return None


def _ensure_match_report(callback_context: Any) -> None:
    if not callback_context.state.get("match_report"):
        run_match_into_state(callback_context.state)
    return None


# ──────────────────────────────────────────────────────────────────────
# ADK agents
# ──────────────────────────────────────────────────────────────────────
def build_doc_parser_agent() -> LlmAgent:
    return LlmAgent(
        name="DocParserAgent",
        model=adk_model("fast"),
        description=(
            "Extracts strict Pydantic JSON from messy PDFs/images/text of Purchase Orders, Delivery "
            "Challans/GRNs, E-Way Bills and Tax Invoices into session.state['parsed_docs']."
        ),
        instruction=(
            "You are DocParserAgent for PayGuard MSME. The session state contains 'raw_documents' "
            "(PO, Delivery Challan/GRN, E-Way Bill, Tax Invoice).\n"
            "Call the tool `parse_case_documents` exactly once. It invokes multimodal Gemini structured "
            "extraction (google-genai SDK) into strict Pydantic schemas and stores the result in "
            "session.state['parsed_docs']. Do not extract or compute fields yourself, and never call any "
            "other tool.\n"
            "After the tool returns, reply with ONE short sentence stating how many documents were parsed "
            "and which document types were recognised."
        ),
        tools=[parse_case_documents],
        after_agent_callback=_ensure_parsed_docs,
        disallow_transfer_to_parent=True,
        disallow_transfer_to_peers=True,
    )


def build_three_way_match_agent() -> LlmAgent:
    return LlmAgent(
        name="ThreeWayMatchAgent",
        model=adk_model("fast"),
        description=(
            "Runs the deterministic Python 3-way match (PO ↔ Challan/GRN ↔ Invoice) on the parsed "
            "documents and writes MatchReport to session.state['match_report']."
        ),
        instruction=(
            "You are ThreeWayMatchAgent for PayGuard MSME. The session state contains 'parsed_docs'.\n"
            "Call the tool `run_match_for_case` exactly once. It executes the deterministic Python rule "
            "engine (GSTIN checksum, HSN, quantity chain invoice ≤ challan ≤ PO, unit rate, CGST/SGST/IGST "
            "math, signed GRN, E-way bill, Udyam) and writes the MatchReport to session.state['match_report'].\n"
            "CRITICAL: never do any arithmetic, tax or quantity comparison yourself. Do not call any other tool.\n"
            "After the tool returns, reply with exactly: the verdict (PASS or FAIL) followed by the blocker "
            "codes, if any, as a single short sentence."
        ),
        tools=[run_match_for_case],
        after_agent_callback=_ensure_match_report,
        disallow_transfer_to_parent=True,
        disallow_transfer_to_peers=True,
    )


def build_ingestion_pipeline() -> SequentialAgent:
    """SequentialAgent enforcing strict order: DocParserAgent → ThreeWayMatchAgent."""
    return SequentialAgent(
        name="DocIngestionPipeline",
        description=(
            "Document ingestion pipeline: DocParserAgent → ThreeWayMatchAgent. Use for any document upload / "
            "3-way match / pre-submission firewall verification request."
        ),
        sub_agents=[build_doc_parser_agent(), build_three_way_match_agent()],
    )


ingestion_pipeline = build_ingestion_pipeline()


def ingestion_event_message(case_context: dict[str, Any], requested: str = "") -> str:
    """Build the task prompt for the ADK ingestion pipeline."""
    return (
        "TASK: Run the document ingestion pipeline for this invoice case.\n"
        f"Case: {case_context.get('case_no', '')} · Supplier: {case_context.get('supplier', {}).get('name', '')} "
        f"· Buyer: {case_context.get('buyer', {}).get('name', '')} · Invoice: {case_context.get('invoice_number', '—')}.\n"
        f"Raw documents to parse: {len(case_context.get('raw_document_count', 0) or []) if isinstance(case_context.get('raw_document_count', 0), list) else case_context.get('raw_document_count', 0)}.\n"
        f"Additional instruction: {requested or 'Parse all documents and run the deterministic 3-way match.'}"
    )

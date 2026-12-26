"""
Inbound buyer-reply triage: deterministic fact extraction + silent-dispute detection.

This module is intentionally regex/rule-first (zero arithmetic, fully testable offline).
When Gemini is live, `extract_reply_facts` may enrich missing fields through structured
extraction (`google-genai` SDK) — it never overrides values that were found verbatim and
it never classifies disputes (that stays deterministic & auditable).
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from config import settings
from schemas import normalize_date_str

log = logging.getLogger("payguard.reply_analysis")

# ──────────────────────────────────────────────────────────────────────
# Dispute taxonomy (priority order matters: first match wins)
# ──────────────────────────────────────────────────────────────────────
DISPUTE_KINDS = ("QUALITY_HOLD", "SHORT_SUPPLY", "RATE_MISMATCH", "GST_2B_MISMATCH", "MISSING_GRN", "OTHER")

_KIND_PATTERNS: dict[str, list[tuple[str, re.Pattern[str]]]] = {
    "QUALITY_HOLD": [
        ("quality hold", re.compile(r"\bquality\s+hold\b", re.I)),
        ("under quality review", re.compile(r"\bunder\s+quality\s+(?:hold|review|inspection|check|testing)\b", re.I)),
        ("torn bags", re.compile(r"\b\d*\s*(?:pp\s+)?(?:woven\s+)?bags?\s+(?:were\s+|are\s+|got\s+|have\s+been\s+)?torn\b|\btorn\s+(?:bags?|during|in\s+transit|packing)\b", re.I)),
        ("damaged goods", re.compile(r"\bdamaged\s+(?:in\s+transit|during|bags?|goods|material|consignment|cartons?)\b|\b(?:bags?|goods|material|consignment|cartons?)\s+(?:were\s+|are\s+|got\s+|is\s+)?damaged\b", re.I)),
        ("low GSM", re.compile(r"\blow\s+gsm\b|\bgsm\s+(?:is\s+|below\s+|under\s+)?(?:low|below|under|fail\w*|testing)\b", re.I)),
        ("stitch strength", re.compile(r"\bstitch\s+strength\b", re.I)),
        ("quality testing", re.compile(r"\bquality\s+(?:team\s+)?(?:testing|test|inspection|check|rejection)\b", re.I)),
        ("quality concern", re.compile(r"\bquality\s+(?:issue|concern|problem|complaint|dispute|objection|observation)\b|\bpoor\s+quality\b", re.I)),
        ("defective goods", re.compile(r"\bdefective\b|\bleak(?:age|ing)\b|\bnot\s+as\s+per\s+(?:spec|specification|po|drawing)\b", re.I)),
        ("goods rejected", re.compile(r"\b(?:material|goods|consignment|lot|bags?|quantity)\s+(?:is\s+|are\s+|was\s+|were\s+|has\s+been\s+|have\s+been\s+)?rejected\b|\brejected\s+(?:the\s+)?(?:lot|consignment|material|goods|quantity|bags?)\b", re.I)),
    ],
    "SHORT_SUPPLY": [
        ("short supply", re.compile(r"\bshort[\s-]*(?:supply|supplied|received|receipt|delivered|shipped)\b", re.I)),
        ("quantity shortage", re.compile(r"\bquantity\s+(?:shortage|short|mismatch|difference|less)\b|\bshortage\s+of\b", re.I)),
        ("pieces short", re.compile(r"\b\d+\s*(?:pcs|pieces|nos|units|bags|kg|mtr|meters?)\s+(?:short|less|missing)\b", re.I)),
        ("less quantity received", re.compile(r"\b(?:received|delivered)\s+(?:only\s+)?(?:less|fewer)\b|\b(?:less|fewer)\s+(?:quantity|qty)\b", re.I)),
    ],
    "RATE_MISMATCH": [
        ("rate mismatch", re.compile(r"\brate\s+(?:mismatch|difference|discrepancy|higher|excess|variance)\b", re.I)),
        ("billed at higher rate", re.compile(r"\b(?:billed|invoiced|charged)\s+(?:at\s+)?(?:a\s+)?higher\s+(?:rate|price)\b", re.I)),
        ("excess billing", re.compile(r"\bexcess(?:ive)?\s+(?:rate|billing|charged|amount)\b", re.I)),
        ("rate deviation", re.compile(r"\b(?:rate|price)\s+(?:deviation|not\s+as\s+per\s+po|exceeds?)\b", re.I)),
        ("debit note for excess", re.compile(r"\bdebit\s+note\b[^.\n]{0,40}\b(?:rate|excess|difference|short)\b", re.I)),
    ],
    "GST_2B_MISMATCH": [
        ("GSTR-2B mismatch", re.compile(r"\bgstr[\s-]?2b\b", re.I)),
        ("GST mismatch", re.compile(r"\bgst\s+(?:mismatch|difference|discrepancy|error|issue|credit)\b", re.I)),
        ("HSN mismatch", re.compile(r"\bhsn\s+(?:mismatch|difference|wrong|incorrect)\b", re.I)),
        ("tax mismatch", re.compile(r"\btax\s+(?:mismatch|difference|discrepancy)\b", re.I)),
        ("ITC mismatch", re.compile(r"\binput\s+tax\s+credit\s+(?:mismatch|not\s+reflected|denied)\b", re.I)),
    ],
    "MISSING_GRN": [
        ("no GRN raised", re.compile(r"\bno\s+grn\s+(?:has\s+been\s+|is\s+|was\s+)?(?:raised|generated|posted|issued|created|received|available)\b", re.I)),
        ("GRN not raised", re.compile(r"\bgrn\s+(?:is\s+|has\s+been\s+|was\s+|yet\s+|not\s+yet\s+)*(?:not\s+(?:yet\s+)?(?:raised|generated|posted|issued|created|received)|pending|blocked|on\s+hold|awaited|awaiting|due)\b", re.I)),
        ("GRN pending", re.compile(r"\b(?:pending|blocked|awaiting)\s+(?:grn|goods\s+receipt)\b", re.I)),
        ("goods receipt note pending", re.compile(r"\bgoods\s+receipt\s+note\b[^.\n]{0,30}\b(?:pending|not\s+raised|not\s+generated|awaiting|blocked)\b", re.I)),
        ("GRN blocked", re.compile(r"\bgrn\s+(?:is\s+)?blocked\b", re.I)),
        ("without GRN", re.compile(r"\bwithout\s+(?:a\s+|any\s+)?grn\b", re.I)),
    ],
    "OTHER": [
        ("dispute", re.compile(r"\bdispute[ds]?\b", re.I)),
        ("objection", re.compile(r"\bobjection\b|\bnot\s+accepted\b|\bnot\s+acceptable\b", re.I)),
        ("debit note", re.compile(r"\bdebit\s+note\b", re.I)),
        ("deduction", re.compile(r"\bduduct(?:ion|ed)\b|\bdeduct(?:ion|ed)\b", re.I)),
        ("payment on hold", re.compile(r"\b(?:payment|invoice|amount|bill)\s+(?:is\s+|has\s+been\s+|kept\s+|put\s+)?(?:on\s+hold|held|withheld|blocked|stopped|delayed)\b", re.I)),
        ("invoice query", re.compile(r"\b(?:query|observation|clarification)\b[^.\n]{0,30}\b(?:invoice|bill|payment)\b|\binvoice\b[^.\n]{0,25}\b(?:query|observation|not\s+booked|not\s+processed)\b", re.I)),
    ],
}
_PRIORITY = ("QUALITY_HOLD", "SHORT_SUPPLY", "RATE_MISMATCH", "GST_2B_MISMATCH", "MISSING_GRN", "OTHER")

_SEVERITY = {
    "QUALITY_HOLD": "HIGH",
    "SHORT_SUPPLY": "HIGH",
    "RATE_MISMATCH": "HIGH",
    "GST_2B_MISMATCH": "MEDIUM",
    "MISSING_GRN": "MEDIUM",
    "OTHER": "LOW",
}

_POSITIVE_PHRASES: list[tuple[str, re.Pattern[str]]] = [
    ("invoice verified", re.compile(r"\bhas\s+been\s+verified\b|\binvoice\s+(?:is\s+)?verified\b", re.I)),
    ("GRN posted", re.compile(r"\bgrn\b[^.\n]{0,30}\b(?:is\s+|has\s+been\s+)?posted\b", re.I)),
    ("SAP booked", re.compile(r"\bbooked\s+under\s+sap\b|\bsap\s+document\b", re.I)),
    ("payment scheduled", re.compile(r"\bpayment\s+(?:is\s+|has\s+been\s+)?(?:scheduled|released|processed|initiated)\b|\bpayment\s+run\b", re.I)),
    ("forwarded to finance", re.compile(r"\bforwarded\s+to\s+(?:finance|accounts|ap|payment)\b", re.I)),
]

# ──────────────────────────────────────────────────────────────────────
# Fact extraction — regex / heuristic
# ──────────────────────────────────────────────────────────────────────
_DATE_TOKEN = r"(\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|\d{4}[-/.]\d{1,2}[-/.]\d{1,2})"

_GRN_STOP = {
    "pending", "blocked", "not", "raised", "generated", "posted", "awaited", "awaiting", "hold",
    "on", "is", "has", "yet", "no", "number", "details", "copy", "status", "report", "under", "till",
    "will", "to", "be", "and", "or", "for", "the", "a", "an", "required", "missing", "entry", "receipt",
    "note", "summary", "in", "at", "by", "of", "from", "with", "due", "also", "was", "were", "been",
    "numbers", "date", "ref", "reference", "may", "should", "kindly", "please", "share",
}
_SAP_STOP = {"booked", "posted", "system", "entry", "number", "document", "invoice", "booking", "processed", "released"}

_GRN_RE = re.compile(r"\bGRN\b(?:\s*(?:No\.?|Number|#))?\s*[:\-]?\s*([/A-Za-z0-9][A-Za-z0-9/\-]{2,29})", re.I)
_SAP_RE = re.compile(
    r"\bSAP\b(?:\s+(?:document|doc\.?|number|no\.?|entry|booking|invoice))?(?:\s*(?:no\.?|number|#))?\s*[:\-#]?\s*([A-Za-z0-9][A-Za-z0-9\-]{5,19})",
    re.I,
)
_DATE_RE = re.compile(_DATE_TOKEN)


def _is_grn_token(token: str) -> bool:
    t = token.strip().strip(".,;:")
    if not t or not re.search(r"\d", t):
        return False
    if t.lower().strip("/-") in _GRN_STOP:
        return False
    return True


def _norm_grn(token: str) -> str:
    t = token.strip().strip(".,;:")
    if t.startswith("/"):
        return "GRN" + t
    return t


def _extract_grn_from_text(text: str) -> tuple[str, str]:
    """Return (grn_number, grn_date) candidates from one message text."""
    candidates: list[tuple[int, str]] = []
    for m in _GRN_RE.finditer(text):
        raw = m.group(1)
        if not _is_grn_token(raw):
            continue
        norm = _norm_grn(raw)
        # reject if the nearest preceding context negates the GRN (e.g. "no GRN ...")
        prefix = text[max(0, m.start() - 18):m.start()].lower()
        if re.search(r"\bno\s+$", prefix) or re.search(r"\bwithout\s+(?:a\s+|any\s+)?$", prefix):
            continue
        score = len(norm) + (6 if "/" in norm else 0) + (2 if norm.upper().startswith("GRN") else 0)
        candidates.append((score, norm))
    grn = ""
    if candidates:
        candidates.sort(key=lambda x: (-x[0],))
        grn = candidates[0][1]

    # GRN date only when explicitly attached to a GRN mention
    grn_date = ""
    for m in re.finditer(r"\bGRN\b[^.\n]{0,45}?\b(?:dated|date)\s*[:\-]?\s*" + _DATE_TOKEN, text, re.I):
        grn_date = normalize_date_str(m.group(1))
        if grn_date:
            break
    if not grn_date:
        m = re.search(r"\bGRN\s+Date\s*[:\-]\s*" + _DATE_TOKEN, text, re.I)
        if m:
            grn_date = normalize_date_str(m.group(1))
    return grn, grn_date


def _extract_sap_from_text(text: str) -> str:
    for m in _SAP_RE.finditer(text):
        tok = m.group(1).strip("-")
        low = tok.lower()
        if low in _SAP_STOP or not re.search(r"\d", tok):
            continue
        if len(re.sub(r"\D", "", tok)) < 4:
            continue
        return tok
    return ""


def _extract_expected_payment_date(text: str) -> str:
    for m in _DATE_RE.finditer(text):
        iso = normalize_date_str(m.group(1))
        if not iso:
            continue
        before = text[max(0, m.start() - 90):m.start()].lower()
        after = text[m.end():m.end() + 40].lower()
        if re.search(r"expected(?:\s+payment)?(?:\s+date)?\s*(?:is|on|by|:)?\s*$|scheduled[^.]{0,40}$|payment\s+run[^.]{0,40}$|(?:will\s+be\s+|to\s+be\s+)?paid\s+(?:on|by)\s*$|payment\s+(?:on|by|date)\s*[:\-]?\s*$", before):
            return iso
        if re.search(r"^\s*(?:is\s+|as\s+)?(?:the\s+)?expected\s+payment|^\s*expected\s+payment", after):
            return iso
    # Fallback: any "expected ... date" anywhere followed by a date token
    m = re.search(r"expect(?:ed)?[^.\n]{0,60}?" + _DATE_TOKEN, text, re.I)
    return normalize_date_str(m.group(1)) if m else ""


def _signals_in_text(text: str) -> dict[str, Any]:
    found: list[dict[str, str]] = []
    kinds: list[str] = []
    for kind in _PRIORITY:
        for label, pat in _KIND_PATTERNS[kind]:
            m = pat.search(text)
            if m:
                kinds.append(kind)
                sent = _sentence_around(text, m.start(), m.end())
                found.append({"kind": kind, "label": label, "phrase": m.group(0), "quote": sent})
    positives: list[str] = []
    for label, pat in _POSITIVE_PHRASES:
        if pat.search(text):
            positives.append(label)
    return {"signals": found, "kinds": _dedupe(kinds), "positives": positives}


def _sentence_around(text: str, start: int, end: int, limit: int = 260) -> str:
    """Return a clean snippet around a match."""
    lo = max(text.rfind(".", 0, start), text.rfind("\n", 0, start), text.rfind("!", 0, start))
    lo = 0 if lo < 0 else lo + 1
    hi_candidates = [i for i in (text.find(".", end), text.find("\n", end), text.find("!", end)) if i != -1]
    hi = min(hi_candidates) + 1 if hi_candidates else len(text)
    sent = re.sub(r"\s+", " ", text[lo:hi]).strip()
    if len(sent) > limit:
        sent = sent[: limit - 1].rstrip() + "…"
    return sent


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for it in items:
        if it not in seen:
            seen.add(it)
            out.append(it)
    return out


def _msg_text(msg: dict[str, Any]) -> str:
    subj = str(msg.get("subject") or "").strip()
    body = str(msg.get("body") or "").strip()
    if subj and subj.lower() not in ("whatsapp message", "sms") and not body.startswith(subj):
        return f"{subj}\n{body}"
    return body or subj


def heuristic_extract_facts(messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Extract acceptance / payment facts from inbound buyer messages deterministically."""
    grn_candidates: list[tuple[int, str]] = []
    grn_date = ""
    sap = ""
    exp_pay = ""
    per_message: list[dict[str, Any]] = []
    positives: list[str] = []
    for msg in messages:
        text = _msg_text(msg)
        grn, gdate = _extract_grn_from_text(text)
        s = _extract_sap_from_text(text)
        e = _extract_expected_payment_date(text)
        sig = _signals_in_text(text)
        if grn:
            score = len(grn) + (6 if "/" in grn else 0) + (2 if grn.upper().startswith("GRN") else 0)
            grn_candidates.append((score, grn))
        if gdate:
            grn_date = gdate
        if s:
            sap = s
        if e:
            exp_pay = e
        positives.extend(sig["positives"])
        per_message.append({
            "message_id": msg.get("message_id") or msg.get("id"),
            "channel": str(msg.get("channel") or "EMAIL").upper(),
            "sender": msg.get("sender") or "",
            "received_at": str(msg.get("received_at") or ""),
            "grn_number": grn,
            "grn_date": gdate,
            "sap_booking_id": s,
            "expected_payment_date": e,
            "dispute_kinds": sig["kinds"],
            "signals": [x["label"] for x in sig["signals"]],
            "positives": sig["positives"],
        })
    grn_number = ""
    if grn_candidates:
        grn_candidates.sort(key=lambda x: (-x[0],))
        grn_number = grn_candidates[0][1]
    positives = _dedupe(positives)
    return {
        "grn_number": grn_number,
        "grn_date": grn_date,
        "sap_booking_id": sap,
        "expected_payment_date": exp_pay,
        "payment_scheduled": "payment scheduled" in positives or bool(exp_pay),
        "invoice_verified": "invoice verified" in positives,
        "grn_posted": "GRN posted" in positives or bool(grn_number),
        "positives": positives,
        "per_message": per_message,
    }


# ──────────────────────────────────────────────────────────────────────
# Optional Gemini enrichment (fills gaps only; never classifies disputes)
# ──────────────────────────────────────────────────────────────────────
_FACT_KEYS = ("grn_number", "grn_date", "sap_booking_id", "expected_payment_date")
# grn_date is optional (the service keeps the GRN date from the challan when the reply omits it)
_CRITICAL_FACT_KEYS = ("grn_number", "sap_booking_id", "expected_payment_date")


def _llm_extract_facts(messages: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Enrich missing facts through the cached structured-extraction factory (Ollama or Gemini free)."""
    from pydantic import BaseModel

    from agents import model_factory

    class ReplyFactsSchema(BaseModel):
        grn_number: str = ""
        grn_date: str = ""
        sap_booking_id: str = ""
        expected_payment_date: str = ""

    corpus = "\n\n".join(
        f"[msg {m.get('message_id') or i + 1} · {m.get('channel', 'EMAIL')} · {m.get('sender', '')}]\n"
        f"Subject: {m.get('subject', '')}\n{m.get('body', '')}"
        for i, m in enumerate(messages)
    )
    prompt = (
        "Read these inbound messages from a corporate buyer's accounts payable / plant stores team. "
        "Extract ONLY facts explicitly stated by the buyer. Never guess.\n"
        "- grn_number: the Goods Receipt Note number if the buyer says a GRN was posted/generated (verbatim, e.g. GRN/2026/88412). If the buyer says GRN is pending / not raised / blocked, leave blank.\n"
        "- grn_date: GRN date only if explicitly stated with the GRN; format YYYY-MM-DD.\n"
        "- sap_booking_id: the SAP document / booking reference the invoice is booked under.\n"
        "- expected_payment_date: the date payment is expected/scheduled; format YYYY-MM-DD.\n"
        "Leave any field blank if not clearly stated.\n\n"
        f"MESSAGES:\n---\n{corpus}\n---"
    )
    try:
        res = model_factory.structured_completion(
            "fast",
            prompt,
            ReplyFactsSchema,
            system_instruction=(
                "You extract verbatim accounts-payable facts from buyer messages. Never compute, guess or invent."
            ),
            cache_kind="reply_facts",
            cache_material={"corpus": corpus},
        )
        data = res.get("data")
        if not data:
            return None
        out: dict[str, Any] = {}
        for key in _FACT_KEYS:
            val = str(data.get(key) or "").strip()
            if key in ("grn_date", "expected_payment_date"):
                val = normalize_date_str(val)
            out[key] = val
        out["_method"] = res.get("method") or "structured"
        return out
    except Exception as exc:
        log.warning("LLM reply-fact extraction failed (%s); using heuristic facts only", exc)
        return None


def extract_reply_facts(messages: list[dict[str, Any]], *, allow_llm: bool = True) -> dict[str, Any]:
    """Heuristic extraction, enriched by structured LLM output only when fields are missing."""
    facts = heuristic_extract_facts(messages)
    facts["extraction_method"] = "heuristic"
    missing = [k for k in _FACT_KEYS if not facts.get(k)]
    need_llm = any(not facts.get(k) for k in _CRITICAL_FACT_KEYS)
    if allow_llm and settings.live_ai_enabled and messages and need_llm:
        llm = _llm_extract_facts(messages)
        if llm:
            filled: list[str] = []
            for key in missing:
                if llm.get(key):
                    facts[key] = llm[key]
                    filled.append(key)
            if facts.get("expected_payment_date"):
                facts["payment_scheduled"] = True
            if facts.get("grn_number"):
                facts["grn_posted"] = True
            method = llm.get("_method") or "structured"
            facts["extraction_method"] = f"heuristic+{method}"
            facts["llm_filled_fields"] = filled
    return facts


# ──────────────────────────────────────────────────────────────────────
# Dispute assessment
# ──────────────────────────────────────────────────────────────────────
def analyze_buyer_messages(
    messages: list[dict[str, Any]],
    *,
    facts: dict[str, Any] | None = None,
    match_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Detect explicit or silent buyer disputes (quality hold, short supply, GST/rate issues, missing GRN)."""
    matches: list[dict[str, Any]] = []
    kinds_seen: list[str] = []
    for msg in messages:
        text = _msg_text(msg)
        for kind in _PRIORITY:
            for label, pat in _KIND_PATTERNS[kind]:
                for m in pat.finditer(text):
                    matches.append({
                        "kind": kind,
                        "label": label,
                        "phrase": m.group(0),
                        "quote": _sentence_around(text, m.start(), m.end()),
                        "message_id": msg.get("message_id") or msg.get("id"),
                        "channel": str(msg.get("channel") or "EMAIL").upper(),
                        "sender": msg.get("sender") or "",
                        "received_at": str(msg.get("received_at") or ""),
                    })
                    if kind not in kinds_seen:
                        kinds_seen.append(kind)
    # Reliability: de-dup same quote+label
    _seen: set[tuple[str, str]] = set()
    unique_matches: list[dict[str, Any]] = []
    for m in matches:
        key = (m["quote"], m["label"])
        if key in _seen:
            continue
        _seen.add(key)
        unique_matches.append(m)

    kind: str | None = None
    if unique_matches:
        for k in _PRIORITY:
            if k in kinds_seen:
                kind = k
                break
    kind_matches = [m for m in unique_matches if m["kind"] == kind]
    # Evidence snippets: prefer the decisive kind, then others; one snippet per sentence/message
    ordered = kind_matches + [m for m in unique_matches if m["kind"] != kind]
    evidence_snippets: list[dict[str, Any]] = []
    seen_snips: set[tuple[Any, str]] = set()
    for m in ordered:
        skey = (m["message_id"], m["quote"])
        if skey in seen_snips:
            continue
        seen_snips.add(skey)
        evidence_snippets.append({
            "message_id": m["message_id"],
            "channel": m["channel"],
            "sender": m["sender"],
            "kind": m["kind"],
            "signal": m["label"],
            "quote": m["quote"],
            "received_at": m["received_at"],
        })
        if len(evidence_snippets) >= 5:
            break

    detected = kind is not None
    labels = _dedupe([m["label"] for m in (kind_matches or unique_matches)])
    if detected:
        confidence = round(min(0.96, 0.62 + 0.07 * len(unique_matches) + 0.04 * len(kinds_seen)), 2)
        severity = _SEVERITY.get(kind or "OTHER", "LOW")
        if match_report and match_report.get("verdict") == "FAIL" and kind in ("QUALITY_HOLD", "SHORT_SUPPLY"):
            severity = "HIGH"
        # Primary quote = most decisive snippet (quality hold / low GSM usually first sentence)
        primary_quote = evidence_snippets[0]["quote"] if evidence_snippets else ""
        reason = " · ".join(labels[:4])
        kind_label = (kind or "OTHER").replace("_", " ").title()
        summary = (
            f"{kind_label} flagged from {len(messages)} buyer message(s): {', '.join(labels[:5])}. "
            f"Evidence: \"{primary_quote[:180]}\""
        )
        last_channel = str(messages[-1].get("channel") or "EMAIL").upper() if messages else "EMAIL"
        suggested_channel = "EMAIL" if any(str(m.get("channel") or "").upper() == "EMAIL" for m in messages) else last_channel
        return {
            "dispute_detected": True,
            "kind": kind,
            "kinds_found": kinds_seen,
            "severity": severity,
            "confidence": confidence,
            "reason": reason,
            "summary": summary,
            "primary_quote": primary_quote,
            "evidence_snippets": evidence_snippets,
            "requires_draft": True,
            "suggested_channel": suggested_channel,
            "suggested_milestone": "DISPUTE_CLARIFICATION",
            "detected_by": "DisputeAndAcceptanceAgent",
        }

    positive_notes = _dedupe(
        [p for m in messages for p in _signals_in_text(_msg_text(m))["positives"]]
        + list((facts or {}).get("positives") or [])
    )
    summary = (
        "No dispute phrase detected; buyer messages indicate acceptance/payment progress"
        + (f" ({', '.join(positive_notes[:4])})" if positive_notes else "")
        + "."
    )
    return {
        "dispute_detected": False,
        "kind": None,
        "kinds_found": [],
        "severity": None,
        "confidence": 0.9 if messages else 0.0,
        "reason": "",
        "summary": summary,
        "primary_quote": "",
        "evidence_snippets": [],
        "requires_draft": False,
        "suggested_channel": "EMAIL",
        "suggested_milestone": None,
        "detected_by": "DisputeAndAcceptanceAgent",
        "positive_notes": positive_notes,
    }


def triage_messages(
    messages: list[dict[str, Any]],
    *,
    match_report: dict[str, Any] | None = None,
    allow_llm: bool = True,
) -> dict[str, Any]:
    """Full deterministic triage: facts + dispute assessment + per-message extraction."""
    facts = extract_reply_facts(messages, allow_llm=allow_llm) if messages else {
        "grn_number": "", "grn_date": "", "sap_booking_id": "", "expected_payment_date": "",
        "payment_scheduled": False, "invoice_verified": False, "grn_posted": False,
        "positives": [], "per_message": [], "extraction_method": "heuristic",
    }
    dispute = analyze_buyer_messages(messages, facts=facts, match_report=match_report)
    # enrich per-message records with dispute flags
    kind = dispute.get("kind")
    per_message = []
    for pm in facts.get("per_message", []):
        kinds = pm.get("dispute_kinds") or []
        per_message.append({
            **pm,
            "dispute_signal": bool(kinds and kind in kinds) if kind else False,
            "dispute_kind": kind if (kind and kind in kinds) else (kinds[0] if kinds else None),
        })
    facts["per_message"] = per_message
    return {"facts": facts, "dispute": dispute, "message_count": len(messages)}

"""Fixture loader: renders date-relative golden MSME datasets into concrete documents/threads."""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

FIXTURES_DIR = Path(__file__).resolve().parent
FIXTURE_IDS = ("clean_flow", "mismatch_case", "missing_grn_dispute")


def _offset_days(today: date, iso_offset: int | str | None) -> str:
    """Offsets may be int days or an ISO date string."""
    if iso_offset is None:
        return ""
    if isinstance(iso_offset, str) and "-" in iso_offset and len(iso_offset) >= 8:
        return iso_offset
    return (today + timedelta(days=int(iso_offset))).isoformat()


def _in(iso: str) -> str:
    if not iso:
        return ""
    y, m, d = iso.split("-")
    return f"{d}-{m}-{y}"


def list_fixture_ids() -> list[str]:
    return list(FIXTURE_IDS)


def load_fixture(fixture_id: str, today: date | None = None) -> dict[str, Any]:
    """Load and render one fixture relative to `today` (defaults to date.today())."""
    today = today or date.today()
    base = FIXTURES_DIR / fixture_id
    raw = json.loads((base / "fixture.json").read_text(encoding="utf-8"))

    offsets: dict[str, Any] = dict(raw.get("case", {}).get("offsets", {}))
    # Always expose these keys in the render context
    keys = [
        "po_date", "challan_date", "invoice_date", "grn_date", "delivery_date",
        "acceptance_date", "expected_payment_date", "eway_valid_until",
    ]
    iso_dates: dict[str, str] = {}
    for key in keys:
        iso = _offset_days(today, offsets.get(key))
        iso_dates[key] = iso
    ctx: dict[str, str] = {"today": today.isoformat(), "today_in": _in(today.isoformat())}
    for key, iso in iso_dates.items():
        ctx[key] = iso
        ctx[f"{key}_in"] = _in(iso) if iso else "—"
    # Case convenience placeholders
    ctx.update({
        "credit_days": str(raw["case"].get("credit_days", 30)),
    })

    def render(text: str) -> str:
        try:
            return text.format(**ctx)
        except (KeyError, IndexError, ValueError):
            return text

    documents: list[dict[str, Any]] = []
    for doc in raw.get("documents", []):
        path = base / doc["path"]
        text = render(path.read_text(encoding="utf-8"))
        documents.append({
            "doc_type": doc["doc_type"],
            "file_name": doc["file_name"],
            "mime_type": doc.get("mime_type", "text/plain"),
            "text": text,
            "path": str(path),
        })

    threads: list[dict[str, Any]] = []
    threads_file = raw.get("threads_file")
    if threads_file and (base / threads_file).exists():
        for msg in json.loads((base / threads_file).read_text(encoding="utf-8")):
            received_at = _offset_days(today, msg.get("received_offset_days", 0)) + "T10:30:00+05:30"
            threads.append({
                "thread_id": msg.get("thread_id", f"thr-{fixture_id}"),
                "message_id": msg.get("message_id"),
                "channel": msg.get("channel", "EMAIL"),
                "direction": msg.get("direction", "INBOUND"),
                "sender": render(msg.get("sender", "")),
                "sender_name": msg.get("sender_name", ""),
                "recipient": render(msg.get("recipient", "")),
                "subject": render(msg.get("subject", "")),
                "body": render(msg.get("body", "")),
                "received_at": received_at,
                "received_offset_days": msg.get("received_offset_days", 0),
            })

    payload = dict(raw)
    payload["rendered_dates"] = iso_dates
    payload["documents"] = documents
    payload["threads"] = threads
    payload["today"] = today.isoformat()
    return payload


def load_all_fixtures(today: date | None = None) -> list[dict[str, Any]]:
    return [load_fixture(fid, today=today) for fid in FIXTURE_IDS]

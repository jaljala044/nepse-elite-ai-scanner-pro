"""Agent-4 CA evidence adapter (incremental consumption).

Consumes Agent-4's bound CA evidence artifacts
(``p_agent4_ca_evidence_ledger_*.json`` and
``p_agent4_suspension_resumption_ledger_*.json``) and converts them
into ``corporate_action_ledger``-compatible event dicts.

Fail-closed contract:
- Only entries whose ``verification_status`` is in
  ``VERIFIED_STATUSES`` AND which carry the dates the event type
  requires become events with ``status="confirmed"``.
- Everything else is reported in ``excluded`` with an explicit
  reason — UNVERIFIED_OCR_REVIEW evidence is never promoted, never
  silently dropped, and never supplies dates it does not have.
- As of Agent-4 @e1c55a9a every entry is UNVERIFIED_OCR_REVIEW with
  null effective/record/ex dates, so this adapter correctly yields
  ZERO usable events — real CA execution stays blocked.
"""
from __future__ import annotations

import json

# verification_status values considered confirmed enough to feed the
# execution simulator. Anything else (incl. UNVERIFIED_OCR_REVIEW)
# is excluded.
VERIFIED_STATUSES = {"VERIFIED", "CONFIRMED", "VERIFIED_PRIMARY"}

_KIND_MAP = {
    "bonus_issue": "bonus",
    "rights_issue": "rights",
    "merger_acquisition": "merger",
    "cash_dividend": "cash_dividend",
    "dividend": "cash_dividend",
    "split": "split",
    "reverse_split": "reverse_split",
    "trading_suspension": "trading_suspension",
    "book_closure": None,   # informational; not an execution event
}

# dates each mapped action type minimally requires (ex_date is the
# PIT anchor for every corporate action; suspensions need a window)
_REQUIRED_DATES = {
    "bonus": ("ex_date",),
    "rights": ("ex_date",),
    "split": ("ex_date",),
    "reverse_split": ("ex_date",),
    "cash_dividend": ("ex_date",),
    "merger": ("ex_date",),
    "trading_suspension": ("suspension_start", "resumption_date"),
}


def _iso(v):
    return str(v)[:10] if v else None


def load_agent4_ca_evidence(path):
    """Load an Agent-4 CA evidence ledger JSON. Returns
    {events, excluded, summary}. Never raises on malformed input."""
    try:
        with open(path) as f:
            doc = json.load(f)
    except (OSError, ValueError) as exc:
        return {"events": [], "excluded": [],
                "summary": {"entries": 0, "usable_events": 0,
                            "error": f"unreadable:{exc}"}}
    entries = doc.get("entries")
    if entries is None and isinstance(doc.get("ledger"), dict):
        # suspension-ledger shape: {"ledger": {SYM: {"events": [...]}}}
        entries = [e for sec in doc["ledger"].values()
                   for e in (sec.get("events") or [])]
    elif isinstance(entries, dict):
        entries = [e for sec in entries.values()
                   for e in (sec.get("events") or [])]
    if not isinstance(entries, list):
        entries = []
    events, excluded = [], []
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            excluded.append({"row": i, "reason": "entry_malformed"})
            continue
        sec = str(e.get("security") or e.get("symbol") or "").upper()
        vs = str(e.get("verification_status", ""))
        ref = {"security": sec,
               "capture_id": e.get("capture_id"),
               "document_sha256": e.get("document_sha256"),
               "verification_status": vs or None}
        kinds = e.get("event_kinds") or ([e.get("kind")]
                                       if e.get("kind") else [])
        if vs not in VERIFIED_STATUSES:
            excluded.append({**ref, "reason":
                             f"verification_status:{vs or 'MISSING'}"})
            continue
        mapped = False
        for kind in kinds:
            action = _KIND_MAP.get(str(kind))
            if action is None:
                if str(kind) not in _KIND_MAP:
                    excluded.append({**ref,
                                     "reason": f"unknown_kind:{kind}"})
                continue
            need = _REQUIRED_DATES.get(action, ())
            if action == "trading_suspension":
                dates = {"start_date": _iso(e.get("suspension_start")),
                         "end_date": _iso(e.get("resumption_date"))}
            else:
                dates = {"ex_date": _iso(e.get("ex_date"))}
            missing = [d for d in need
                       if not dates.get("start_date" if
                                        d == "suspension_start"
                                        else "end_date" if
                                        d == "resumption_date"
                                        else "ex_date")]
            if missing:
                excluded.append({**ref, "reason":
                                 f"missing_dates:{','.join(missing)}"})
                continue
            # entitlement fields are NOT fabricated: ratio/cash
            # amounts stay absent unless the evidence carries them;
            # corporate_action_ledger treats absent entitlement as
            # excluded, never as a neutral 1.0
            ev = {"symbol": sec, "action_type": action,
                  "status": "confirmed",
                  "available_at": e.get("knowledge_date")
                  or e.get("published_at")
                  or e.get("announcement_date"),
                  "announced_at": e.get("announcement_date"),
                  "capture_id": e.get("capture_id"),
                  "document_sha256": e.get("document_sha256"),
                  "source_authority": e.get("source_authority"),
                  "verification_status": vs}
            if action == "trading_suspension":
                ev.update(dates)
            else:
                ev["ex_date"] = dates["ex_date"]
                if e.get("record_date"):
                    ev["record_date"] = _iso(e.get("record_date"))
                if e.get("entitlement_ratio") is not None:
                    ev["factor"] = e.get("entitlement_ratio")
            events.append(ev)
            mapped = True
        if not mapped and kinds:
            excluded.append({**ref, "reason": "no_mappable_kind"})
    return {"events": events, "excluded": excluded,
            "summary": {"entries": len(entries),
                        "usable_events": len(events),
                        "excluded": len(excluded),
                        "admitted_records": 0,
                        "label": "agent4_ca_evidence_research_only"}}

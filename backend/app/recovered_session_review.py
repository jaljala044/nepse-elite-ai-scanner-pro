"""Diagnostic overlay for the existing Issue #20 market-activity evidence.

No recovered row enters the canonical calendar or any eligibility evaluator.
The source payloads remain in their original archive commits.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path

from .historical_scope import EXCHANGE_ZONE, rolling_start
from .session_calendar import load_calendar_bytes

ROOT = Path(__file__).resolve().parents[2]
LEDGER = ROOT / "data/reference/issue20_recovered_session_review_2026-12-21.json"
LEDGER_SHA256 = "a9f8df5ed89170cb69053ed355dec03076738a75d36f1b3f12f62dcbd3916b64"
HEX = re.compile(r"[0-9a-f]{64}")


def _timestamp(value: str) -> datetime:
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.utcoffset() is None:
        raise ValueError("recovery timestamp requires timezone")
    return stamp.astimezone(timezone.utc)


def build_recovered_session_review(calendar_path: Path, available_as_of: str,
                                   years: int) -> dict:
    """Read-only cross-check: preserve closed conflicts and not-yet-known dates."""
    cutoff = _timestamp(available_as_of)
    if cutoff > datetime.now(timezone.utc):
        raise ValueError("future review cutoff")
    end = cutoff.astimezone(EXCHANGE_ZONE).date()
    start = rolling_start(end, years)
    raw = LEDGER.read_bytes()
    if hashlib.sha256(raw).hexdigest() != LEDGER_SHA256:
        raise ValueError("recovered session ledger digest mismatch")
    document = json.loads(raw)
    if (document["schema_version"] != 1
            or document["purpose"] != "review_only_market_activity_candidates"
            or document["rights_status"] != "unverified"
            or document["independent_acceptance"] != "pending"):
        raise ValueError("unexpected review contract")
    times = [_timestamp(document[key]) for key in (
        "price_volume_retrieved_at", "price_volume_receipt_at",
        "summary_retrieved_at", "crosscheck_recorded_at")]
    if times[1] < times[0] or times[3] < max(times[:3]):
        raise ValueError("invalid recovery chronology")
    available_at = max(times)
    calendar_raw = calendar_path.read_bytes()
    calendar = load_calendar_bytes(calendar_raw)
    result = []
    unseen = 0
    seen = set()
    for row in document["rows"]:
        day = date.fromisoformat(row["date"])
        positive = row["positive_security_rows"]
        if (day.isoformat() != row["date"] or day in seen
                or not HEX.fullmatch(row["response_sha256"])
                or type(positive) is not int or positive <= 0
                or type(row["summary_traded_scrips"]) is not int
                or row["summary_traded_scrips"] != positive
                or day > min(times[0], times[2]).astimezone(EXCHANGE_ZONE).date()):
            raise ValueError("invalid recovery candidate")
        seen.add(day)
        if not start <= day <= end:
            continue
        if available_at > cutoff:
            unseen += 1
            continue
        baseline = calendar.get(day)
        status = baseline["status"] if baseline else "missing"
        if baseline and status.startswith("verified_"):
            if _timestamp(baseline["verified_at_utc"]) > cutoff:
                status = "baseline_evidence_after_cutoff"
        if status in {"verified_closed", "verified_exceptional_closed"}:
            disposition = "closure_conflict_requires_review"
        elif status in {"verified_open", "verified_exceptional_open"}:
            disposition = "already_verified_open"
        else:
            disposition = "candidate_open_requires_review"
        result.append({**row, "baseline_status_as_of": status,
                       "disposition": disposition})
    if len(seen) != 229:
        raise ValueError("recovered session cohort count mismatch")
    return {
        "scope_start": start.isoformat(), "scope_end": end.isoformat(),
        "ledger_sha256": LEDGER_SHA256,
        "baseline_calendar_sha256": hashlib.sha256(calendar_raw).hexdigest(),
        "available_as_of": cutoff.isoformat(),
        "review_available_at": available_at.isoformat(),
        "as_of_candidate_count": len(result),
        "withheld_after_cutoff_count": unseen,
        "positive_security_rows": sum(r["positive_security_rows"] for r in result),
        "candidate_open_requires_review": sum(r["disposition"] == "candidate_open_requires_review" for r in result),
        "closure_conflict_requires_review": sum(r["disposition"] == "closure_conflict_requires_review" for r in result),
        "already_verified_open": sum(r["disposition"] == "already_verified_open" for r in result),
        "rights_status": "unverified", "independent_acceptance": "pending",
        "calendar_promoted": False, "counts_toward_eligibility": False,
        "records": result,
    }

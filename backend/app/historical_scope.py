"""Read-only point-in-time calendar scope audit; never an admission gate."""
from datetime import date, datetime, timedelta
from calendar import monthrange
from zoneinfo import ZoneInfo

from .session_calendar import schedule_candidate

OPEN = {"verified_open", "verified_exceptional_open"}
CLOSED = {"verified_closed", "verified_exceptional_closed"}
ARCHIVE_START = date(2015, 1, 1)


def rolling_start(end: date, years: int) -> date:
    """Inclusive anniversary boundary; clamp leap day to month end."""
    if type(end) is not date or type(years) is not int or years not in (3, 5):
        raise ValueError("expected date and three or five years")
    year = end.year - years
    return date(year, end.month, min(end.day, monthrange(year, end.month)[1]))


def _timestamp(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.utcoffset() is None:
        raise ValueError("timezone required")
    return parsed


def audit_scope(calendar, *, available_as_of: str, years: int | None = None,
                warmup_start: date | None = None):
    """Audit loaded calendar rows; missing schedule candidates stay unresolved.

    Scope boundaries are exchange-local dates. The caller supplies a decision
    cutoff and any earlier causal warmup boundary. No session count or strategy
    readiness is inferred from the resulting audit.
    """
    cutoff = _timestamp(available_as_of)
    end = cutoff.astimezone(ZoneInfo("Asia/Kathmandu")).date()
    start = ARCHIVE_START if years is None else rolling_start(end, years)
    if start > end:
        raise ValueError("scope starts after cutoff")
    if warmup_start is not None and (type(warmup_start) is not date or warmup_start > start):
        raise ValueError("invalid warmup boundary")
    audit_start = warmup_start if warmup_start is not None else start
    groups = {"verified_open": [], "verified_closed": [], "unresolved": [],
              "schedule_only_non_session": []}
    reasons = {}
    day = audit_start
    while True:
        row = calendar.get(day)
        key = day.isoformat()
        state = row.get("status") if row is not None else None
        if state in OPEN | CLOSED:
            try:
                available = _timestamp(row["verified_at_utc"])
                if available > cutoff:
                    raise ValueError("future verification")
            except (KeyError, TypeError, ValueError, AttributeError):
                groups["unresolved"].append(key)
                reasons[key] = "verification_missing_or_after_cutoff"
            else:
                groups["verified_open" if state in OPEN else "verified_closed"].append(key)
        elif row is not None:
            groups["unresolved"].append(key)
            reasons[key] = "calendar_status_not_verified"
        elif schedule_candidate(day)[0]:
            groups["unresolved"].append(key)
            reasons[key] = "expected_session_evidence_missing"
        else:
            groups["schedule_only_non_session"].append(key)
        if day == end:
            break
        day += timedelta(days=1)
    return {"policy_version": "historical-scope-v1",
            "scope_start": start.isoformat(), "scope_end": end.isoformat(),
            "audit_start": audit_start.isoformat(), "available_as_of": cutoff.isoformat(),
            "years": years, "groups": groups, "unresolved_reasons": reasons,
            "candidate_gaps_resolved": not groups["unresolved"],
            "canonical_promotion_allowed": False, "training_allowed": False,
            "calendar_certification_claimed": False,
            "warmup_sufficiency_claimed": False}


def audit_historical_windows(calendar, *, available_as_of: str):
    return {name: audit_scope(calendar, available_as_of=available_as_of, years=years)
            for name, years in (("operational", 3), ("research", 5), ("extended", None))}

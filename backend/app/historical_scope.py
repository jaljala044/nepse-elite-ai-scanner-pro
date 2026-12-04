"""Read-only point-in-time calendar scope audit; never an admission gate."""
from datetime import date, datetime, timedelta
from calendar import monthrange
from zoneinfo import ZoneInfo

from .session_calendar import schedule_candidate

OPEN = {"verified_open", "verified_exceptional_open"}
CLOSED = {"verified_closed", "verified_exceptional_closed"}
ARCHIVE_START = date(2015, 1, 1)
# Owner-directed market-data scope: 2011-01-01..2014-12-31 observations are
# excluded from every analytical consumer; pre-2011 records are preserved
# separately and 2015+ is the primary analytical history. Lifecycle,
# identity, provenance and audit evidence are unaffected — this predicate
# applies to market observations (session/trade dates) only.
EXCLUDED_SCOPE_START = date(2011, 1, 1)
EXCLUDED_SCOPE_END = date(2014, 12, 31)
PRE_ARCHIVE_END = date(2010, 12, 31)


def _scope_day(value):
    """Normalize a date/datetime or ISO value to a date; None when
    unparseable. Naive or aware datetimes resolve to their own date —
    callers that need timezone interpretation normalize upstream."""
    if type(value) is date:
        return value
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            return None
    return None


def is_excluded_market_date(value) -> bool:
    """True when a market-observation date falls inside the excluded
    2011-2014 window. Unparseable values return False — callers keep their
    own invalid-date handling."""
    day = _scope_day(value)
    return day is not None and EXCLUDED_SCOPE_START <= day <= EXCLUDED_SCOPE_END


def market_scope_status(value) -> str:
    """Classify a market-observation date for coverage reporting:
    ``excluded_2011_2014``, ``pre_2011_archive`` or ``analytical_2015_plus``.
    Returns ``unparseable`` for invalid input."""
    day = _scope_day(value)
    if day is None:
        return "unparseable"
    if day <= PRE_ARCHIVE_END:
        return "pre_2011_archive"
    if day <= EXCLUDED_SCOPE_END:
        return "excluded_2011_2014"
    return "analytical_2015_plus"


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


def audit_calendar_file(path, *, available_as_of: str):
    """Validate canonical CSV structure and bind the audit to exact input bytes."""
    import hashlib
    from pathlib import Path
    from .session_calendar import load_calendar

    path = Path(path)
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    calendar = load_calendar(path)
    after = hashlib.sha256(path.read_bytes()).hexdigest()
    if before != after:
        raise ValueError("calendar changed during audit")
    windows = audit_historical_windows(calendar, available_as_of=available_as_of)
    return {"calendar_sha256": before, "windows": windows,
            "summary": {name: {key: len(dates) for key, dates in window["groups"].items()}
                        for name, window in windows.items()},
            "canonical_promotion_allowed": False, "training_allowed": False}


def main():
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calendar", required=True)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    report = audit_calendar_file(args.calendar, available_as_of=args.as_of)
    output = Path(args.output)
    if output.resolve() == Path(args.calendar).resolve():
        parser.error("output must not overwrite the input calendar")
    if output.exists():
        parser.error("output already exists; choose a new evidence report path")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, sort_keys=True)
        handle.write("\n")


if __name__ == "__main__":
    main()

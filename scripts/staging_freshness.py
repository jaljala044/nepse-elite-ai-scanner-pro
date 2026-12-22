"""Point-in-time freshness against completed NEPSE trading sessions."""
from datetime import date, datetime, time, timedelta, timezone


def completed_session_freshness(sessions, now=None, data_as_of=None):
    """Return completed-session comparison; unknown if none has completed.

    NEPSE's session close is 15:15 Nepal time. The 15:30 boundary is retained
    as a conservative publication buffer. A calendar containing only future
    or currently in-progress sessions cannot certify freshness.
    """
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now_must_be_timezone_aware")
    normalized = []
    for item in sessions or []:
        try:
            normalized.append(date.fromisoformat(str(item)[:10]))
        except (TypeError, ValueError):
            raise ValueError("calendar_session_invalid") from None
    normalized = sorted(set(normalized))
    npt = now.astimezone(timezone.utc) + timedelta(hours=5, minutes=45)
    npt_day = npt.date()
    in_progress = npt_day in normalized and (
        npt.hour, npt.minute, npt.second) < (15, 30, 0)
    completed = [d for d in normalized
                 if d < npt_day or (d == npt_day and not in_progress)]
    expected = completed[-1].isoformat() if completed else None
    stale = None
    if expected is not None and data_as_of is not None:
        try:
            observed = date.fromisoformat(str(data_as_of)[:10])
            stale = observed < date.fromisoformat(expected)
        except (TypeError, ValueError):
            stale = None
    return {
        "expected_session": expected,
        "latest_completed_session": expected,
        "session_in_progress": bool(in_progress),
        "stale": stale,
    }

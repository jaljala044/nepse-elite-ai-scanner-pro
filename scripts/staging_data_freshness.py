"""Classify staging readiness freshness without treating missing evidence as fresh."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

SESSION_DATE_FIELDS = (
    "latest_session",
    "as_of",
    "last_session_date",
    "data_as_of",
)


def classify_readiness(
    payload: object, *, today: date, max_age_days: int = 10
) -> str:
    """Return FRESH, STALE, FUTURE, UNKNOWN, or INVALID."""
    if max_age_days < 0 or not isinstance(payload, dict):
        return "INVALID"

    saw_invalid_value = False
    for field in SESSION_DATE_FIELDS:
        if field not in payload:
            continue
        value = payload[field]
        if value is None or value == "":
            continue
        if not isinstance(value, str):
            saw_invalid_value = True
            continue
        try:
            if len(value) == 10:
                session_date = date.fromisoformat(value)
            else:
                timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
                if timestamp.tzinfo is None or timestamp.utcoffset() is None:
                    raise ValueError("timestamp_timezone_required")
                session_date = timestamp.astimezone(
                    ZoneInfo("Asia/Kathmandu")).date()
        except ValueError:
            saw_invalid_value = True
            continue

        age_days = (today - session_date).days
        if age_days < 0:
            return "FUTURE"
        return "FRESH" if age_days <= max_age_days else "STALE"

    return "INVALID" if saw_invalid_value else "UNKNOWN"


def classify_json(raw: str, *, today: date, max_age_days: int = 10) -> str:
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        return "INVALID"
    return classify_readiness(payload, today=today, max_age_days=max_age_days)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-age-days", type=int, default=10)
    args = parser.parse_args()
    if args.max_age_days < 0:
        parser.error("--max-age-days must be non-negative")

    raw = sys.stdin.read()
    today = datetime.now(ZoneInfo("Asia/Kathmandu")).date()
    print(classify_json(raw, today=today, max_age_days=args.max_age_days))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

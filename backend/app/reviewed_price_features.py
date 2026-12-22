"""Compute existing descriptive price features from a signed history bundle.

The caller must first verify the complete normalized bundle and original
capture against the review ledger. This module does not certify sessions,
adjustments, or finality and never authorizes trading.
"""
from datetime import date, timedelta, timezone
from decimal import Decimal, InvalidOperation
from math import isfinite

from .market_structure import detect_structure
from .scanner import quality_errors
from .trend_features import minervini_trend_template
from .volume_vsa_features import volume_vsa_features
from .source_trust_registry import _utc


def reviewed_price_features(record, *, symbol, security_id, cutoff,
                            latest_verified_session: str | None = None,
                            verified_sessions: set[str] | None = None,
                            unresolved_open_sessions: set[str] | None = None):
    """Reject mixed identity, incomplete candles and malformed histories."""
    rows = record.get("history")
    sessions = record.get("reviewed_sessions")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1500:
        raise ValueError("invalid_history")
    if not isinstance(sessions, list) or len(sessions) != len(rows):
        raise ValueError("invalid_reviewed_sessions")
    boundary = _utc(cutoff, "decision_cutoff")
    capture_available = _utc(record["available_at"], "capture_available_at")
    if capture_available > boundary:
        raise ValueError("future_history_capture")
    local_day = boundary.astimezone(timezone(timedelta(hours=5, minutes=45))).date()
    normalized = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("invalid_history_row")
        if row.get("symbol") != symbol or row.get("security_id") != security_id:
            raise ValueError("history_identity_mismatch")
        day = date.fromisoformat(row["session_date"])
        if day.isoformat() != row["session_date"] or day > local_day:
            raise ValueError("invalid_history_date")
        available = _utc(row["available_at"], "available_at")
        if available.astimezone(timezone(timedelta(hours=5, minutes=45))).date() < day:
            raise ValueError("history_available_before_session")
        if available > boundary:
            raise ValueError("future_history_row")
        if available > capture_available:
            raise ValueError("history_row_after_capture")
        if row.get("completed") is not True:
            raise ValueError("incomplete_candle")
        decimal_values = {}
        values = {}
        for name in ("open", "high", "low", "close", "volume"):
            raw_value = row[name]
            if isinstance(raw_value, bool):
                raise ValueError("invalid_numeric_field")
            try:
                exact_value = Decimal(str(raw_value).strip())
            except (InvalidOperation, TypeError, ValueError):
                raise ValueError("invalid_numeric_field") from None
            if (not exact_value.is_finite()
                    or (exact_value < 0 if name == "volume" else exact_value <= 0)
                    or (name == "volume" and exact_value != exact_value.to_integral_value())):
                raise ValueError("invalid_numeric_field")
            value = float(exact_value)
            if not isfinite(value):
                raise ValueError("invalid_numeric_field")
            decimal_values[name] = exact_value
            values[name] = value
        if (decimal_values["high"] < max(decimal_values["open"], decimal_values["close"],
                                         decimal_values["low"])
                or decimal_values["low"] > min(decimal_values["open"], decimal_values["close"])):
            raise ValueError("invalid_ohlc")
        normalized.append({"session_date": day.isoformat(), "date": day.isoformat(), **values})
    normalized.sort(key=lambda row: row["session_date"])
    days = [row["session_date"] for row in normalized]
    if len(set(days)) != len(days) or sessions != days:
        raise ValueError("history_session_mismatch")
    if quality_errors(normalized):
        raise ValueError("history_structural_quality_failed")
    trend = minervini_trend_template(normalized)
    volume = volume_vsa_features(normalized)
    structure = detect_structure(normalized)
    latest_verified = None
    if isinstance(latest_verified_session, str):
        try:
            parsed_latest = date.fromisoformat(latest_verified_session)
            if parsed_latest.isoformat() == latest_verified_session and parsed_latest <= local_day:
                latest_verified = latest_verified_session
        except ValueError:
            latest_verified = None
    calendar_rows_verified = (
        verified_sessions is not None
        and all(day in verified_sessions for day in days)
    )
    expected_calendar_window = (
        sorted(day for day in verified_sessions if days[0] <= day <= days[-1])
        if verified_sessions is not None else []
    )
    missing_history_sessions = (
        [day for day in expected_calendar_window if day not in set(days)]
        if verified_sessions is not None else []
    )
    # Include unresolved sessions through the decision's local calendar
    # date, even when they occur after the last available candle. Such a
    # session makes coverage stale; it does not require a fabricated candle.
    unresolved_open_window = (
        sorted(day for day in (unresolved_open_sessions or set())
               if days[0] <= day <= local_day.isoformat())
    )
    complete_calendar_coverage = (
        verified_sessions is not None
        and calendar_rows_verified
        and expected_calendar_window == days
        and not unresolved_open_window
    )
    session_coverage_current = (
        latest_verified is not None and days[-1] == latest_verified
        and complete_calendar_coverage
    )
    return {
        "history_sessions": len(days), "last_session": days[-1],
        "latest_verified_session": latest_verified,
        "session_coverage_status": "current" if session_coverage_current else "stale_or_unverified",
        "unverified_history_sessions": (
            [] if verified_sessions is None
            else [day for day in days if day not in verified_sessions]
        ),
        "missing_history_sessions": missing_history_sessions,
        "unresolved_open_sessions": unresolved_open_window,
        "trend": trend, "volume": volume, "structure": structure,
        "research_checks": {
            "data_quality": ("pass" if session_coverage_current else "unavailable"),
            "trend_structure": ("unavailable" if not session_coverage_current or trend["status"] != "observed" or structure["status"] != "screened"
                                else "pass" if all(trend["checks"].values()) and structure["bias"] == "bullish"
                                else "block" if structure["bias"] == "bearish" else "warn"),
            "volume_confirmation": ("unavailable" if not session_coverage_current or volume["status"] != "observed"
                                    else "pass" if volume["interpretation"] == "demand_response_observed"
                                    else "block" if volume["interpretation"] == "supply_response_observed" else "warn"),
        },
        "production_eligible": False,
    }

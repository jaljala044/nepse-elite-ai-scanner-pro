"""Per-equity/per-session completeness audit inside rolling policy windows.

Review-only reporting primitive. It never admits, repairs, splices or
promotes OHLCV, and it never authorizes replay, backtests or training.
Callers supply an already-audited calendar scope (``audit_scope`` /
``audit_historical_windows`` output), an effective-dated lifecycle record
in the ``historical_eligibility`` shape, and the set of sessions where the
equity has a verified observation. Missing sessions stay missing; nothing
is inferred.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Iterable, Mapping

from .historical_eligibility import _day, _lifecycle_state

_POLICY_VERSION = "rolling-window-completeness-v1"
_WINDOWS = ("operational", "research")


def _coverage_set(value: Any, symbol: str) -> set[str]:
    """Normalize caller-supplied coverage to canonical ISO session dates."""
    if value is None:
        return set()
    days = set()
    for item in value:
        if isinstance(item, str):
            days.add(_day(item, "coverage_session_date").isoformat())
        elif isinstance(item, dict):
            days.add(_day(item.get("session_date"), "coverage_session_date").isoformat())
        else:
            raise ValueError(f"invalid_coverage_entry_for_{symbol}")
    return days


def audit_equity_window_completeness(
    *,
    symbol: str,
    lifecycle: Mapping[str, Any],
    windows: Mapping[str, Mapping[str, Any]],
    coverage: Mapping[str, Any],
    minimum_coverage_ratio: Decimal | str | int | float = "0.95",
) -> dict:
    """Classify expected vs covered sessions for one equity per policy window.

    ``windows`` maps window name (``operational`` = 3y, ``research`` = 5y)
    to an ``audit_scope`` result. ``coverage`` maps symbol -> iterable of
    session dates (strings or row dicts with ``session_date``) where the
    equity has a verified observation. Expected sessions are verified-open
    calendar dates inside the window where the lifecycle state is
    ``active``; suspended/not-listed/delisted/merger-boundary sessions are
    explained absences, not gaps.
    """
    if not isinstance(symbol, str) or not symbol.strip() or symbol != symbol.strip():
        raise ValueError("invalid_symbol")
    if not isinstance(lifecycle, dict):
        raise ValueError("invalid_lifecycle")
    if not isinstance(windows, dict) or not windows:
        raise ValueError("invalid_windows")
    try:
        ratio = Decimal(str(minimum_coverage_ratio))
    except Exception:
        raise ValueError("invalid_minimum_coverage_ratio") from None
    if not ratio.is_finite() or ratio < 0 or ratio > 1:
        raise ValueError("invalid_minimum_coverage_ratio")

    covered = _coverage_set(coverage.get(symbol), symbol)
    per_window = {}
    blockers = []
    for name in sorted(windows):
        window = windows[name]
        if not isinstance(window, dict):
            raise ValueError(f"invalid_window_{name}")
        scope_start = _day(window.get("scope_start"), f"{name}_scope_start")
        scope_end = _day(window.get("scope_end"), f"{name}_scope_end")
        groups = window.get("groups") or {}
        open_sessions = groups.get("verified_open") or []
        expected, covered_days, missing = [], [], []
        lifecycle_excluded = {"suspended": 0, "not_listed": 0,
                              "delisted": 0, "merger_boundary": 0}
        for raw in open_sessions:
            day = _day(raw, f"{name}_verified_open")
            if day < scope_start or day > scope_end:
                continue
            state = _lifecycle_state(day, lifecycle)
            if state != "active":
                lifecycle_excluded[state] = lifecycle_excluded.get(state, 0) + 1
                continue
            iso = day.isoformat()
            expected.append(iso)
            if iso in covered:
                covered_days.append(iso)
            else:
                missing.append(iso)
        total = len(expected)
        coverage_ratio = (Decimal(len(covered_days)) / Decimal(total)
                          if total else Decimal(0))
        window_blockers = []
        if groups.get("unresolved"):
            window_blockers.append("unresolved_calendar_dates_in_window")
        if total == 0:
            window_blockers.append("no_expected_active_sessions")
        if missing:
            window_blockers.append("missing_session_coverage")
        if total and coverage_ratio < ratio:
            window_blockers.append("below_minimum_coverage_ratio")
        blockers.extend(f"{name}:{item}" for item in window_blockers)
        per_window[name] = {
            "scope_start": scope_start.isoformat(),
            "scope_end": scope_end.isoformat(),
            "expected_active_sessions": total,
            "covered_sessions": len(covered_days),
            "missing_sessions": missing,
            "missing_session_count": len(missing),
            "coverage_ratio": str(coverage_ratio),
            "minimum_coverage_ratio": str(ratio),
            "lifecycle_excluded_sessions": lifecycle_excluded,
            "blockers": window_blockers,
        }

    return {
        "policy_version": _POLICY_VERSION,
        "symbol": symbol,
        "windows": per_window,
        "blockers": blockers,
        "complete_in_all_windows": not blockers,
        "canonical_promotion_allowed": False,
        "admission_allowed": False,
        "approved_backtest": False,
        "training_allowed": False,
        "production_recommendation_allowed": False,
    }


def audit_universe_window_completeness(
    *,
    equities: Iterable[tuple[str, Mapping[str, Any]]],
    windows: Mapping[str, Mapping[str, Any]],
    coverage: Mapping[str, Any],
    minimum_coverage_ratio: Decimal | str | int | float = "0.95",
) -> dict:
    """Run the per-equity audit across a register; never aggregates away gaps."""
    results = []
    for symbol, lifecycle in equities:
        results.append(audit_equity_window_completeness(
            symbol=symbol, lifecycle=lifecycle, windows=windows,
            coverage=coverage,
            minimum_coverage_ratio=minimum_coverage_ratio))
    return {
        "policy_version": _POLICY_VERSION,
        "equities": len(results),
        "results": results,
        "equities_with_blockers": sum(1 for r in results if r["blockers"]),
        "canonical_promotion_allowed": False,
        "admission_allowed": False,
        "approved_backtest": False,
        "training_allowed": False,
        "production_recommendation_allowed": False,
    }

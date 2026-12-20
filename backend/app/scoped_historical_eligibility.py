"""Scoped lifecycle review adapter. Never authorizes replay or training."""
from datetime import date
from .historical_scope import audit_scope
from .historical_eligibility import build_lifecycle_eligibility_manifest, _day


def review_scoped_history(records, *, calendar, symbol, lifecycle,
                          available_as_of, years=3, warmup_start=None,
                          required_warmup_sessions=200, minimum_sessions=120):
    if years not in (3, 5):
        raise ValueError("unsupported_operational_or_research_window")
    if type(required_warmup_sessions) is not int or required_warmup_sessions < 0:
        raise ValueError("invalid_required_warmup_sessions")
    if type(minimum_sessions) is not int or minimum_sessions < 1:
        raise ValueError("invalid_minimum_sessions")
    scope = audit_scope(calendar, available_as_of=available_as_of,
                        years=years, warmup_start=warmup_start)
    start = date.fromisoformat(scope["audit_start"])
    end = date.fromisoformat(scope["scope_end"])
    boundary = scope["scope_start"]
    selected, archived, future = [], [], []
    for row in records:
        if not isinstance(row, dict):
            raise ValueError("invalid_observation_record")
        day = _day(row.get("session_date"), "session_date")
        if day < start:
            archived.append(day.isoformat())
        elif day > end:
            future.append(day.isoformat())
        else:
            selected.append(row)
    blockers = []
    if scope["requested_scope_start"] != boundary:
        blockers.append("rolling_window_predates_retained_scope")
    if scope["groups"]["unresolved"]:
        blockers.append("unresolved_calendar_dates")
    if future:
        blockers.append("future_observations")
    sessions = scope["groups"]["verified_open"]
    segment = None
    warmup_count = 0
    active_count = 0
    active_expected = 0
    active_classified = 0
    if sessions:
        segment = build_lifecycle_eligibility_manifest(
            selected, symbol=symbol, verified_sessions=sessions,
            verified_closed_dates=scope["groups"]["verified_closed"],
            lifecycle=lifecycle, required_warmup_sessions=required_warmup_sessions,
            minimum_sessions=minimum_sessions, available_as_of=available_as_of)
        if segment["blockers"]:
            blockers.append("lifecycle_segment_blocked")
        for row in segment["rows"]:
            if row["session_date"] >= boundary and row["lifecycle_state"] == "active":
                active_expected += 1
                if row["classification"] in {"traded", "no_trade"} and not row["reasons"]:
                    active_classified += 1
            if row["classification"] == "traded" and not row["reasons"]:
                if row["session_date"] < boundary:
                    warmup_count += 1
                else:
                    active_count += 1
    else:
        blockers.append("no_verified_open_sessions")
    if warmup_count < required_warmup_sessions:
        blockers.append("insufficient_pre_window_traded_warmup")
    if active_count < minimum_sessions:
        blockers.append("insufficient_in_window_traded_sessions")
    return {"scope": scope, "segment_review": segment,
            "archived_observation_dates": sorted(archived),
            "future_observation_dates": sorted(future),
            "pre_window_traded_warmup_count": warmup_count,
            "in_window_traded_count": active_count,
            "in_window_expected_active_sessions": active_expected,
            "in_window_classified_active_sessions": active_classified,
            "in_window_classified_coverage": active_classified / active_expected if active_expected else None,
            "blockers": blockers,
            "review_candidate": not blockers,
            "exploratory_replay_allowed": False,
            "approved_backtest": False,
            "canonical_promotion_allowed": False,
            "training_allowed": False}

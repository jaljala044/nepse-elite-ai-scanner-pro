"""Independent daily EMA 9/55 research reference; never authorize trades.

Only the explicitly recoverable setup conditions are evaluated. Support is
an owner-confirmed reference price, not an automatically detected level.
The full original stop/target/exit specification is not source-verified.
"""
from datetime import date
from math import fsum, isfinite, isclose
from numbers import Real

METHOD = "ema9_55_daily_research_v2"
MAX_SUPPORT_DISTANCE_PCT = 3.0
EXIT_RULES_STATUS = "FIRST_RESISTANCE_OR_TRAILING_STOP_OR_COMPLETED_CLOSE_BELOW_EMA9"


def _positive_real(value):
    try:
        return (not isinstance(value, bool) and isinstance(value, Real)
                and isfinite(value) and value > 0)
    except (OverflowError, TypeError, ValueError):
        return False


def ema_series(values, period):
    """Return aligned SMA-seeded EMA values, None before the seed."""
    if isinstance(period, bool) or not isinstance(period, int) or period < 1:
        raise ValueError("invalid_period")
    values = list(values)
    if any(not _positive_real(x) for x in values):
        raise ValueError("invalid_close")
    output = [None] * len(values)
    if len(values) < period:
        return output
    alpha = 2 / (period + 1)
    output[period - 1] = fsum(x / period for x in values[:period])
    for i in range(period, len(values)):
        output[i] = alpha * values[i] + (1 - alpha) * output[i - 1]
    return output


def observe_daily(
    rows,
    *,
    as_of,
    verified_sessions=None,
    range_bound=None,
    not_near_resistance=None,
    support_reference_price=None,
    latest_candle_complete=None,
):
    """Evaluate known daily setup conditions as a research observation.

    Required caller attestations:
      * verified_sessions: independently verified exchange sessions, including
        the next session after the latest observed bar when known.
      * range_bound and not_near_resistance: explicit context decisions.
      * support_reference_price: a manually confirmed support reference.
      * latest_candle_complete: True only for a completed daily candle.

    This function does not identify support/resistance, verify source rights,
    establish PIT eligibility, apply corporate actions, model volume/liquidity,
    or authorize an order. No future bar is used at or before the as_of cutoff.
    """
    result = dict(
        method=METHOD,
        status="unavailable",
        action="NO TRADE",
        research_only=True,
        production_eligible=False,
        signals_enabled=False,
        probability=None,
        as_of=as_of,
        crossover_date=None,
        confirmation_date=None,
        next_entry_session=None,
        ema9=None,
        ema55=None,
        above=False,
        support_reference_price=None,
        support_distance_pct=None,
        support_aligned=False,
        range_bound=range_bound if type(range_bound) is bool else None,
        not_near_resistance=(
            not_near_resistance if type(not_near_resistance) is bool else None
        ),
        latest_candle_complete=(
            latest_candle_complete if type(latest_candle_complete) is bool else None
        ),
        context_complete=False,
        known_conditions_met=False,
        entry_price=None,
        entry_price_status="AWAITING_NEXT_SESSION_OPEN",
        exit_rules_status=EXIT_RULES_STATUS,
        stop_target_status="AWAITING_NEXT_SESSION_MANUAL_STOP_TARGET",
        trailing_stop_status="AWAITING_MANUAL_CONFIRMATION",
        reason="unavailable",
    )
    try:
        cutoff = date.fromisoformat(as_of)
        if cutoff.isoformat() != as_of:
            raise ValueError("invalid_cutoff")

        prefix = []
        for row in rows:
            day_text = row["date"]
            day = date.fromisoformat(day_text)
            if day.isoformat() != day_text:
                raise ValueError("invalid_date")
            if day <= cutoff:
                close = row["close"]
                if not _positive_real(close):
                    raise ValueError("invalid_close")
                prefix.append((day, close))

        prefix.sort(key=lambda item: item[0])
        days = [day for day, _ in prefix]
        if len(days) != len(set(days)):
            raise ValueError("duplicate_session")
        if not days:
            return dict(result, reason="no_observed_rows")

        closes = [close for _, close in prefix]
        fast, slow = ema_series(closes, 9), ema_series(closes, 55)

        if verified_sessions is None:
            return dict(result, reason="missing_verified_calendar")
        calendar = []
        for value in verified_sessions:
            session = date.fromisoformat(value)
            if session.isoformat() != value:
                raise ValueError("invalid_calendar_date")
            calendar.append(session)
        if len(calendar) != len(set(calendar)):
            raise ValueError("duplicate_calendar_session")
        calendar.sort()

        expected = [d for d in calendar if days[0] <= d <= cutoff]
        if days != expected:
            return dict(result, reason="incomplete_or_mismatched_calendar")
        if len(days) < 56:
            return dict(result, reason="insufficient_ema_warmup")
    except (ValueError, TypeError, KeyError, OverflowError):
        return dict(result, reason="invalid_input")

    crossover = None
    for i in range(55, len(days)):
        if fast[i - 1] <= slow[i - 1] and fast[i] > slow[i]:
            crossover = days[i]
        elif fast[i] <= slow[i]:
            crossover = None

    latest_day = days[-1]
    latest_close = closes[-1]
    above = fast[-1] > slow[-1]
    confirmation = None
    if (crossover is not None and latest_day > crossover
            and latest_candle_complete is True and latest_close > fast[-1]):
        confirmation = latest_day

    future_sessions = [d for d in calendar if d > latest_day]
    next_entry = future_sessions[0] if future_sessions else None

    support_distance = None
    support_aligned = False
    if _positive_real(support_reference_price):
        support_distance = 100 * (latest_close / support_reference_price - 1)
        if not isfinite(support_distance):
            return dict(result, reason="nonfinite_support_distance")
        support_aligned = (support_distance >= 0 and (
            support_distance <= MAX_SUPPORT_DISTANCE_PCT
            or isclose(support_distance, MAX_SUPPORT_DISTANCE_PCT, rel_tol=0.0, abs_tol=1e-9)
        ))

    context_complete = (
        type(range_bound) is bool
        and type(not_near_resistance) is bool
        and _positive_real(support_reference_price)
        and type(latest_candle_complete) is bool
    )
    conditions_met = bool(
        crossover is not None
        and above
        and confirmation is not None
        and range_bound is True
        and not_near_resistance is True
        and support_aligned
        and next_entry is not None
    )

    if crossover is None:
        reason = "no_active_bullish_ema9_ema55_crossover"
    elif confirmation is None:
        reason = "no_completed_post_crossover_close_above_ema9"
    elif range_bound is not True:
        reason = "range_bound_context_not_confirmed"
    elif not_near_resistance is not True:
        reason = "resistance_context_not_confirmed"
    elif not _positive_real(support_reference_price):
        reason = "owner_confirmed_support_reference_missing"
    elif not support_aligned:
        reason = "support_broken_or_distance_exceeds_3_percent"
    elif next_entry is None:
        reason = "next_verified_session_unavailable"
    else:
        reason = "research_conditions_met_exit_rules_blocked"

    return dict(
        result,
        status="research_only",
        last_observed_date=latest_day.isoformat(),
        crossover_date=crossover.isoformat() if crossover else None,
        confirmation_date=confirmation.isoformat() if confirmation else None,
        next_entry_session=next_entry.isoformat() if next_entry else None,
        ema9=fast[-1],
        ema55=slow[-1],
        last_close=latest_close,
        above=above,
        support_reference_price=(
            float(support_reference_price)
            if _positive_real(support_reference_price) else None
        ),
        support_distance_pct=support_distance,
        support_aligned=support_aligned,
        context_complete=context_complete,
        known_conditions_met=conditions_met,
        reason=reason,
    )


def qualify_next_session_entry(
    observation=None,
    *,
    next_session_date=None,
    next_session_open=None,
):
    """Record the next-session opening reference without extra strategy filters.

    The core EMA 9/55 strategy specifies entry on the next verified session.
    This function records the observed open only; it does not infer a fill,
    apply a gap/volume/liquidity/news/corporate-action/R:R filter, or place an
    order. Optional execution analysis belongs outside this baseline rule set.
    """
    result = {
        "status": "unavailable", "action": "NO TRADE", "research_only": True,
        "production_eligible": False, "signals_enabled": False,
        "entry_session": None, "entry_price": None,
        "entry_price_status": "AWAITING_NEXT_SESSION_OPEN", "reason": "unavailable",
    }
    if (not isinstance(observation, dict)
            or observation.get("method") != METHOD
            or observation.get("research_only") is not True
            or observation.get("production_eligible") is not False
            or observation.get("signals_enabled") is not False
            or observation.get("known_conditions_met") is not True
            or observation.get("latest_candle_complete") is not True):
        return dict(result, reason="daily_setup_conditions_not_met")
    if next_session_date != observation.get("next_entry_session"):
        return dict(result, reason="next_session_date_mismatch")
    if not _positive_real(next_session_open):
        return dict(result, reason="next_session_open_unavailable")
    return dict(
        result, status="research_only", entry_session=next_session_date,
        entry_price=float(next_session_open),
        entry_price_status="OBSERVED_NEXT_SESSION_OPEN",
        reason="next_session_open_recorded_research_only",
    )

def evaluate_exit_condition(
    observation,
    *,
    first_resistance_reached=False,
    trailing_stop_hit=False,
):
    """Report the original exit triggers; never place or submit an order.

    First resistance and trailing-stop hits are explicit external observations.
    The EMA exit is a completed daily close below EMA 9 (not EMA 55).
    """
    if not isinstance(observation, dict):
        return {"status": "unavailable", "action": "NO TRADE", "exit_triggered": False,
                "reason": "observation_unavailable"}
    triggers = []
    if first_resistance_reached is True:
        triggers.append("first_resistance_reached")
    if trailing_stop_hit is True:
        triggers.append("trailing_stop_hit")
    close_below_ema9 = False
    if observation.get("latest_candle_complete") is True:
        close, ema9 = observation.get("last_close"), observation.get("ema9")
        if _positive_real(close) and _positive_real(ema9) and close < ema9:
            close_below_ema9 = True
            triggers.append("completed_close_below_ema9")
    if triggers:
        reason = triggers[0] if len(triggers) == 1 else "multiple_exit_triggers"
    elif observation.get("latest_candle_complete") is not True:
        reason = "daily_close_not_complete"
    elif not _positive_real(observation.get("last_close")) or not _positive_real(observation.get("ema9")):
        reason = "ema9_close_unavailable"
    else:
        reason = "exit_condition_not_met"
    return {
        "status": "research_only", "action": "NO TRADE",
        "exit_triggered": bool(triggers), "exit_triggers": triggers,
        "close_below_ema9": close_below_ema9, "reason": reason,
        "production_eligible": False, "signals_enabled": False,
    }

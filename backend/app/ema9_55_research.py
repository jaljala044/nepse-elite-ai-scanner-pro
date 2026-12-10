"""Independent daily EMA 9/55 research primitives; never authorize trades.

SMA-seeded EMA is a documented calculation convention, not a claim about
the original presenter's chart platform. Entry/exit rules remain unverified.
"""
from datetime import date
from math import fsum, isfinite
from numbers import Real

METHOD = "ema9_55_daily_research_v1"


def ema_series(values, period):
    """Return aligned EMA values, with None before the SMA seed."""
    if isinstance(period, bool) or not isinstance(period, int) or period < 1:
        raise ValueError("invalid_period")
    values = list(values)
    if any(isinstance(x, bool) or not isinstance(x, Real)
           or not isfinite(x) or x <= 0 for x in values):
        raise ValueError("invalid_close")
    output = [None] * len(values)
    if len(values) < period:
        return output
    alpha = 2 / (period + 1)
    output[period - 1] = fsum(x / period for x in values[:period])
    for i in range(period, len(values)):
        output[i] = alpha * values[i] + (1 - alpha) * output[i - 1]
    return output


def observe_daily(rows, *, as_of, verified_sessions=None,
                  range_bound=None, near_support=None):
    """Evaluate a date-bounded research observation, not a trade signal.

    Caller must supply separately verified calendar sessions and context.
    No thresholds for range or support are invented. Context booleans are
    caller assertions, not verified exchange facts. No admission is inferred. Source publication times are not verified here.
    """
    result = dict(method=METHOD, status="unavailable", action="NO TRADE",
                  research_only=True, production_eligible=False,
                  signals_enabled=False, probability=None,
                  crossover_date=None, ema9=None, ema55=None,
                  above=False, context_complete=False)
    try:
        cutoff = date.fromisoformat(as_of)
        if cutoff.isoformat() != as_of:
            raise ValueError("invalid_cutoff")
        prefix = []
        for row in rows:
            day = date.fromisoformat(row["date"])
            if day.isoformat() != row["date"]:
                raise ValueError("invalid_date")
            if day <= cutoff:
                prefix.append((day, row["close"]))
        prefix.sort(key=lambda item: item[0])
        days = [day for day, _ in prefix]
        if len(days) != len(set(days)):
            raise ValueError("duplicate_session")
        closes = [close for _, close in prefix]
        fast, slow = ema_series(closes, 9), ema_series(closes, 55)
        if verified_sessions is None:
            return dict(result, reason="missing_verified_calendar")
        calendar = [date.fromisoformat(x) for x in verified_sessions]
        if len(calendar) != len(set(calendar)):
            raise ValueError("duplicate_calendar_session")
        expected = sorted(d for d in calendar if days and days[0] <= d <= cutoff)
        if not days or days != expected:
            return dict(result, reason="incomplete_or_mismatched_calendar")
        if len(days) < 56:
            return dict(result, reason="insufficient_ema_warmup")
    except (ValueError, TypeError, KeyError, OverflowError):
        return dict(result, reason="invalid_input")
    cross = None
    for i in range(55, len(days)):
        if fast[i - 1] <= slow[i - 1] and fast[i] > slow[i]:
            cross = days[i].isoformat()
        elif fast[i] <= slow[i]:
            cross = None
    above = fast[-1] > slow[-1]
    complete = type(range_bound) is bool and type(near_support) is bool
    return dict(result, status="research_only", as_of=as_of,
                last_observed_date=days[-1].isoformat(),
                ema9=fast[-1], ema55=slow[-1], above=above,
                crossover_date=cross, context_complete=complete,
                range_bound=range_bound if type(range_bound) is bool else None,
                near_support=near_support if type(near_support) is bool else None,
                known_conditions_met=bool(cross and range_bound is True
                                          and near_support is True),
                reason="original_entry_exit_rules_not_fully_verified")

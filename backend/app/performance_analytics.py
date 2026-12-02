"""Performance analytics for NEPSE strategy evaluation (T07).

Consumes trade/outcome records and produces the full metric set.
Insufficient samples are reported explicitly — never silently zero
or extrapolated. All ratios are fractions unless suffixed _pct.
"""
from __future__ import annotations

import math
from decimal import Decimal, InvalidOperation

METHODOLOGY_VERSION = "p3-performance-analytics-1.0.0"
MIN_SAMPLE_DEFAULT = 30


def _f(value):
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _series(trades, field):
    return [x for x in (_f(t.get(field)) for t in trades or [])
            if x is not None]


def max_drawdown(equity_curve):
    """Peak-to-trough max drawdown fraction from an equity curve."""
    vals = [_f(v) for v in (equity_curve or [])]
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    peak, mdd = vals[0], 0.0
    for v in vals:
        peak = max(peak, v)
        if peak > 0:
            mdd = max(mdd, (peak - v) / peak)
    return mdd


def sharpe_ratio(returns, *, periods_per_year=252, risk_free=0.0):
    """Annualized Sharpe; None on insufficient/degenerate input."""
    r = [x for x in (_f(v) for v in (returns or [])) if x is not None]
    if len(r) < 2:
        return None
    mean = sum(r) / len(r)
    var = sum((x - mean) ** 2 for x in r) / (len(r) - 1)
    sd = math.sqrt(var)
    if sd == 0:
        return None
    return (mean - risk_free) / sd * math.sqrt(periods_per_year)


def sortino_ratio(returns, *, periods_per_year=252, risk_free=0.0):
    r = [x for x in (_f(v) for v in (returns or [])) if x is not None]
    if len(r) < 2:
        return None
    mean = sum(r) / len(r)
    downside = [min(0.0, x - risk_free) for x in r]
    dd = math.sqrt(sum(x * x for x in downside) / len(r))
    if dd == 0:
        return None
    return (mean - risk_free) / dd * math.sqrt(periods_per_year)


def cagr(equity_curve, *, periods_per_year=252):
    """CAGR from an equity curve; None if <2 points or non-positive."""
    vals = [_f(v) for v in (equity_curve or [])]
    vals = [v for v in vals if v is not None and v > 0]
    if len(vals) < 2:
        return None
    n = len(vals) - 1
    return (vals[-1] / vals[0]) ** (periods_per_year / n) - 1


def evaluate_trades(trades, *, equity_curve=None, returns=None,
                    holding_periods_per_year=252,
                    minimum_sample=MIN_SAMPLE_DEFAULT):
    """Full T07 metric set over a trade list.

    trades: dicts with optional keys net_return_pct, gross_return_pct,
    exit_reason in {target, stop, time_exit_close, ...}, side,
    outcome in {win, loss, hold}.
    Returns explicit insufficient_sample state below threshold.
    """
    trades = list(trades or [])
    n = len(trades)
    rets = _series(trades, "net_return_pct")
    # normalize returns to fractions for ratios
    frac = [r / 100.0 for r in rets]
    wins = [r for r in frac if r > 0]
    losses = [r for r in frac if r < 0]
    gross_w = sum(wins)
    gross_l = -sum(losses)
    avg_w = sum(wins) / len(wins) if wins else None
    avg_l = sum(losses) / len(losses) if losses else None
    expectancy = (sum(frac) / n) if n else None
    profit_factor = (gross_w / gross_l) if gross_l > 0 else (
        None if gross_w == 0 else float("inf"))
    reasons = _series_trades(trades, "exit_reason")
    hit = {
        "target": reasons.count("target") / n if n else None,
        "stop": reasons.count("stop") / n if n else None,
        "time_exit": sum(1 for r in reasons
                         if r and r.startswith("time_exit")) / n
        if n else None,
    }
    insufficient = n < minimum_sample
    out = {
        "methodology_version": METHODOLOGY_VERSION,
        "sample_size": n,
        "minimum_sample": minimum_sample,
        "insufficient_sample": insufficient,
        "win_rate_pct": (len(wins) / n * 100) if n else None,
        "average_gain_pct": (avg_w * 100) if avg_w is not None else None,
        "average_loss_pct": (avg_l * 100) if avg_l is not None else None,
        "profit_factor": profit_factor,
        "expectancy_pct": (expectancy * 100)
        if expectancy is not None else None,
        "max_drawdown_pct": (max_drawdown(equity_curve) * 100)
        if equity_curve else None,
        "cagr_pct": (cagr(equity_curve,
                          periods_per_year=holding_periods_per_year)
                     * 100) if equity_curve else None,
        "sharpe": sharpe_ratio(
            returns if returns is not None else frac,
            periods_per_year=holding_periods_per_year),
        "sortino": sortino_ratio(
            returns if returns is not None else frac,
            periods_per_year=holding_periods_per_year),
        "reward_risk": (abs(avg_w / avg_l)
                        if avg_w is not None and avg_l not in
                        (None, 0) else None),
        "exit_hit_rates": hit,
        "buy_sell_accuracy": _accuracy(trades),
        "hold_performance_pct": _hold_perf(trades),
        "note": ("metrics below minimum_sample are indicative only; "
                 "insufficient_sample=True marks unreliable estimates"),
    }
    return out


def _series_trades(trades, field):
    return [str(t.get(field)) for t in trades if t.get(field) is not None]


def _accuracy(trades):
    """BUY/SELL directional accuracy where outcomes are labelled."""
    labelled = [t for t in trades
                if t.get("side") in ("BUY", "SELL")
                and t.get("outcome") in ("win", "loss", "hold")]
    if not labelled:
        return {"sample_size": 0, "accuracy_pct": None}
    correct = sum(1 for t in labelled
                  if (t["side"] == "BUY") == (t["outcome"] == "win"))
    return {"sample_size": len(labelled),
            "accuracy_pct": correct / len(labelled) * 100}


def _hold_perf(trades):
    holds = [_f(t.get("net_return_pct")) for t in trades
             if t.get("outcome") == "hold" or
             str(t.get("exit_reason", "")).startswith("time_exit")]
    holds = [h for h in holds if h is not None]
    return (sum(holds) / len(holds)) if holds else None


def evaluate_portfolio_sessions(sessions, *, periods_per_year=252):
    """Summarize aligned end-of-session portfolio and benchmark observations."""
    from datetime import date

    rows = list(sessions)
    dates = [date.fromisoformat(row["date"]) for row in rows]
    if dates != sorted(set(dates)):
        raise ValueError("portfolio_sessions_must_be_unique_and_chronological")
    equity = [_f(row.get("equity")) for row in rows]
    if not equity or any(value is None or value <= 0 for value in equity):
        return {"status": "insufficient_equity", "sample_size": len(rows)}

    changes = [right / left - 1 for left, right in zip(equity, equity[1:])]
    peak = equity[0]
    duration = longest_drawdown = longest_loss = loss_streak = 0
    for value, change in zip(equity[1:], changes):
        peak = max(peak, value)
        duration = duration + 1 if value < peak else 0
        longest_drawdown = max(longest_drawdown, duration)
        loss_streak = loss_streak + 1 if change < 0 else 0
        longest_loss = max(longest_loss, loss_streak)

    def exposures(field):
        values = [_f(row.get(field)) for row in rows]
        if any(value is None or value < 0 for value in values):
            return None
        return [value / nav for value, nav in zip(values, equity)]

    gross = exposures("gross_exposure")
    position = exposures("largest_position")
    benchmark = [_f(row.get("benchmark")) for row in rows]
    relative = (equity[-1] / equity[0] - benchmark[-1] / benchmark[0]
                if len(benchmark) >= 2
                and all(value is not None and value > 0 for value in benchmark) else None)
    enough_moves = len(changes) >= 2
    return {
        "status": "evaluated" if enough_moves else "insufficient_sample",
        "sample_size": len(rows),
        "max_drawdown_pct": max_drawdown(equity) * 100,
        "longest_drawdown_sessions": longest_drawdown,
        "longest_losing_streak_sessions": longest_loss,
        "sharpe": sharpe_ratio(changes, periods_per_year=periods_per_year) if enough_moves else None,
        "sortino": sortino_ratio(changes, periods_per_year=periods_per_year) if enough_moves else None,
        "average_capital_utilization_pct": sum(gross) / len(gross) * 100 if gross else None,
        "maximum_gross_exposure_pct": max(gross) * 100 if gross else None,
        "maximum_position_concentration_pct": max(position) * 100 if position else None,
        "benchmark_relative_return_pp": relative * 100 if relative is not None else None,
    }

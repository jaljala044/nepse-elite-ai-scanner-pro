"""Performance analytics v2 (BT09-BT13).

Full metric set with mathematically correct denominators:
missing returns are excluded from samples, never counted as zero.
All outputs JSON-safe (no NaN/Infinity). Synthetic results must never
be presented as real performance.
"""
from __future__ import annotations

import math
from datetime import date
from decimal import Decimal

METHODOLOGY_VERSION = "p3-performance-analytics-2.0.0"
MIN_SAMPLE_DEFAULT = 30


def _f(value):
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _clean(obj):
    """Recursively replace non-finite floats with None (JSON-safe)."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    return obj


def _rets(trades, field="net_return_pct"):
    """Valid sample only — None/missing returns excluded entirely."""
    return [x / 100.0 for x in
            (_f(t.get(field)) for t in (trades or []))
            if x is not None]


def max_drawdown_mtm(equity_curve):
    """Mark-to-market max drawdown fraction over an equity curve."""
    vals = [v for v in (_f(x) for x in (equity_curve or []))
            if v is not None]
    if len(vals) < 2:
        return None
    peak, mdd = vals[0], 0.0
    for v in vals:
        peak = max(peak, v)
        if peak > 0:
            mdd = max(mdd, (peak - v) / peak)
    return mdd


def drawdown_profile(equity_curve):
    """ISA-BT018 — drawdown duration/recovery metrics over an equity
    curve (list of numeric equity values, chronological).

    Returns None-safe dict:
      max_drawdown_pct       deepest peak-to-trough fraction *100
      max_drawdown_duration  longest consecutive sessions below peak
      time_underwater_pct    share of observations below running peak
      current_drawdown_pct   drawdown at the final observation
      unrecovered_drawdown   True when final equity < running peak
      longest_recovery       longest sessions from trough to new peak
      recovery_factor        (final/peak - 1) / max_drawdown, or None
    """
    vals = [v for v in (_f(x) for x in (equity_curve or []))
            if v is not None]
    if len(vals) < 2:
        return {"max_drawdown_pct": None, "max_drawdown_duration": 0,
                "time_underwater_pct": None, "current_drawdown_pct": None,
                "unrecovered_drawdown": None,
                "longest_recovery": None, "recovery_factor": None,
                "sample_size": len(vals)}
    peak = vals[0]
    mdd = 0.0
    max_dd_dur = dd_dur = 0
    underwater = 0
    longest_recovery = 0
    in_dd = False
    trough_idx = None
    for i, v in enumerate(vals):
        if v >= peak:
            if in_dd and trough_idx is not None:
                longest_recovery = max(longest_recovery,
                                       i - trough_idx)
            peak = v
            dd_dur = 0
            in_dd = False
            trough_idx = None
            continue
        underwater += 1
        dd_dur += 1
        in_dd = True
        if trough_idx is None or v < vals[trough_idx]:
            trough_idx = i
        max_dd_dur = max(max_dd_dur, dd_dur)
        if peak:
            mdd = max(mdd, (peak - v) / peak)
    current_dd = ((peak - vals[-1]) / peak * 100) if peak else 0.0
    total_ret = (vals[-1] / vals[0] - 1) if vals[0] else 0.0
    rf = (total_ret / mdd) if mdd > 0 else None
    return {
        "max_drawdown_pct": mdd * 100,
        "max_drawdown_duration": max_dd_dur,
        "time_underwater_pct": underwater / len(vals) * 100,
        "current_drawdown_pct": float(current_dd),
        "unrecovered_drawdown": bool(vals[-1] < peak),
        "longest_recovery": longest_recovery if longest_recovery else None,
        "recovery_factor": float(rf) if rf is not None else None,
        "sample_size": len(vals),
    }


def _ratio(returns, periods_per_year, downside_only=False,
           risk_free=0.0):
    """Annualized ratio. The dispersion term is the std-dev of the
    underlying return observations and MUST NOT depend on the
    risk-free rate — only the excess-return numerator does."""
    r = [x for x in (_f(v) for v in (returns or [])) if x is not None]
    if len(r) < 2:
        return None
    mean = sum(r) / len(r)
    excess = mean - risk_free
    if downside_only:
        dev = [min(0.0, x - risk_free) for x in r]
        denom = math.sqrt(sum(x * x for x in dev) / len(r))
    else:
        # sample std-dev of raw returns — rf-independent by construction
        denom = math.sqrt(sum((x - mean) ** 2 for x in r) / (len(r) - 1))
    if denom == 0:
        return None
    return excess / denom * math.sqrt(periods_per_year)


def sharpe_ratio(returns, *, periods_per_year=None, risk_free=0.0):
    """Annualized Sharpe. periods_per_year MUST be the verified
    observation frequency — irregular trade returns have unknown
    frequency and MUST NOT be annualized as if daily."""
    if periods_per_year is None:
        return None
    return _ratio(returns, periods_per_year, risk_free=risk_free)


def sortino_ratio(returns, *, periods_per_year=None, risk_free=0.0):
    if periods_per_year is None:
        return None
    return _ratio(returns, periods_per_year, downside_only=True,
                  risk_free=risk_free)


def cagr(equity_curve, *, periods_per_year=None,
         start_date=None, end_date=None):
    """CAGR on ACTUAL elapsed time when dates supplied, else on
    observation count (periods_per_year required then). A zero or
    negative equity observation is capital exhaustion — reported
    explicitly, never silently dropped."""
    raw = [_f(x) for x in (equity_curve or [])]
    if any(v is not None and v <= 0 for v in raw):
        return {"capital_exhausted": True, "cagr": None,
                "reason": "nonpositive_equity_observation"}
    vals = [v for v in raw if v is not None and v > 0]
    base = {"capital_exhausted": False, "cagr": None}
    if len(vals) < 2:
        return base
    if start_date and end_date:
        try:
            days = (date.fromisoformat(str(end_date)[:10]) -
                    date.fromisoformat(str(start_date)[:10])).days
        except (TypeError, ValueError):
            return base
        if days <= 0:
            return base
        years = days / 365.25
    else:
        if periods_per_year is None:
            base["reason"] = "unknown_observation_frequency"
            return base
        years = (len(vals) - 1) / periods_per_year
        if years <= 0:
            return base
    base["cagr"] = (vals[-1] / vals[0]) ** (1 / years) - 1
    return base


def _cagr_report(equity_curve, **kw):
    r = cagr(equity_curve, **kw)
    if isinstance(r, dict):
        out = dict(r)
        if out.get("cagr") is not None:
            out["cagr_pct"] = out["cagr"] * 100
        return out
    return {"capital_exhausted": False,
            "cagr": r, "cagr_pct": (r * 100) if r is not None else None}


def annualized_volatility(returns, *, periods_per_year=None):
    """Annualized sample volatility. periods_per_year MUST be the
    verified observation frequency; irregular trade returns have
    unknown frequency and MUST NOT be annualized."""
    if periods_per_year is None:
        return None
    r = [x for x in (_f(v) for v in (returns or [])) if x is not None]
    if len(r) < 2:
        return None
    mean = sum(r) / len(r)
    var = sum((x - mean) ** 2 for x in r) / (len(r) - 1)
    return math.sqrt(var) * math.sqrt(periods_per_year)


def calmar_ratio(equity_curve, *, periods_per_year=None,
                 start_date=None, end_date=None):
    """CAGR / |max_drawdown|. Both legs must be computable; returns
    None when either is undefined — never a fabricated ratio."""
    c = cagr(equity_curve, periods_per_year=periods_per_year,
             start_date=start_date, end_date=end_date)
    cagr_v = c.get("cagr") if isinstance(c, dict) else c
    mdd = max_drawdown_mtm(equity_curve)
    if cagr_v is None or mdd is None or mdd == 0:
        return None
    return cagr_v / abs(mdd)


def consecutive_streaks(trades, *, field="net_return_pct"):
    """Longest and current win/loss streaks over the trade sequence.
    Zero/None returns break a streak (not counted as win or loss)."""
    best_w = best_l = cur_w = cur_l = 0
    for t in trades or []:
        v = _f(t.get(field)) if isinstance(t, dict) else None
        if v is None or v == 0:
            cur_w = cur_l = 0
            continue
        if v > 0:
            cur_w += 1
            cur_l = 0
            best_w = max(best_w, cur_w)
        else:
            cur_l += 1
            cur_w = 0
            best_l = max(best_l, cur_l)
    return {"max_consecutive_wins": best_w,
            "max_consecutive_losses": best_l,
            "current_win_streak": cur_w,
            "current_loss_streak": cur_l,
            "sample_size": sum(1 for t in (trades or [])
                               if isinstance(t, dict)
                               and _f(t.get(field)) not in (None, 0))}


def _s(d):
    """Canonical decimal string without trailing zeros."""
    if not isinstance(d, Decimal):
        d = Decimal(str(d))
    return format(d.normalize(), "f")


def turnover_metrics(records, *, equity_curve=None):
    """Turnover and transaction costs from complete execution evidence only.

    Missing quantity/price/side means the aggregate denominator is unknown;
    missing fees means fee totals and cost drag are unknown, never zero.
    """
    gross = Decimal("0")
    fees = Decimal("0")
    fee_missing = 0
    execution_missing = 0
    execution_invalid = 0
    n = 0
    try:
        record_rows = list(records) if records is not None else None
    except TypeError:
        record_rows = None
    if record_rows == []:
        eq_vals = [v for v in (_f(x) for x in (equity_curve or []))
                   if v is not None and v > 0]
        mean_eq = (sum(eq_vals) / len(eq_vals)) if eq_vals else None
        return {
            "orders_counted": 0, "execution_records_seen": 0,
            "execution_missing_count": 0, "execution_invalid_count": 0,
            "execution_evidence_status": "empty",
            "gross_notional": "0", "partial_gross_notional": "0",
            "total_fees": "0", "fee_evidence_incomplete": False,
            "fee_missing_count": 0, "mean_equity": mean_eq,
            "turnover_ratio": 0.0 if mean_eq else None,
            "cost_drag_pct": 0.0 if mean_eq else None, "reason": None,
        }
    total_records = 0
    for r in record_rows or []:
        if not isinstance(r, dict):
            total_records += 1
            execution_invalid += 1
            continue
        side = str(r.get("side", "")).upper()
        # HOLD / NO_TRADE are decisions, not executions; exclude them from
        # the execution denominator and gross turnover.
        if side in {"HOLD", "NO_TRADE", "NO TRADE"}:
            continue
        total_records += 1
        q = _f(r.get("quantity"))
        p = _f(r.get("price"))
        if q is None or p is None:
            execution_missing += 1
            continue
        if q <= 0 or p <= 0 or side not in ("BUY", "SELL"):
            execution_invalid += 1
            continue
        n += 1
        gross += Decimal(str(q)) * Decimal(str(p))
        fv = _f(r.get("fee"))
        if fv is None or fv < 0:
            fee_missing += 1
        else:
            fees += Decimal(str(fv))
    eq_vals = [v for v in (_f(x) for x in (equity_curve or []))
               if v is not None and v > 0]
    mean_eq = (sum(eq_vals) / len(eq_vals)) if eq_vals else None
    execution_complete = (total_records > 0 and n == total_records
                          and execution_missing == 0
                          and execution_invalid == 0)
    fee_complete = execution_complete and fee_missing == 0
    return {
        "orders_counted": n,
        "execution_records_seen": total_records,
        "execution_missing_count": execution_missing,
        "execution_invalid_count": execution_invalid,
        "execution_evidence_status": (
            "unavailable" if n == 0 else
            "complete" if execution_complete else "incomplete"),
        "gross_notional": _s(gross) if execution_complete else None,
        "partial_gross_notional": _s(gross) if n else None,
        "total_fees": _s(fees) if fee_complete else None,
        "fee_evidence_incomplete": not fee_complete,
        "fee_missing_count": fee_missing,
        "mean_equity": mean_eq,
        "turnover_ratio": (float(gross) / mean_eq
                           if execution_complete and mean_eq else None),
        "cost_drag_pct": (float(fees) / mean_eq * 100
                          if fee_complete and mean_eq else None),
        "reason": ("execution_evidence_unavailable" if n == 0 else
                   "execution_evidence_incomplete" if not execution_complete
                   else "fee_evidence_incomplete" if not fee_complete
                   else None),
    }


def exposure_adjusted_performance(period_returns, exposure):
    """Return per unit of average exposure. exposure: fractions in
    [0,1] aligned with period_returns; missing/zero exposure yields
    None — never divides by zero."""
    r = [_f(x) for x in (period_returns or [])]
    e = [_f(x) for x in (exposure or [])]
    if len(r) != len(e) or not r:
        return {"sample_size": 0, "exposure_adjusted_return": None,
                "reason": "length_mismatch_or_empty"}
    pairs = [(a, b) for a, b in zip(r, e)
             if a is not None and b is not None]
    if not pairs:
        return {"sample_size": 0, "exposure_adjusted_return": None,
                "reason": "no_valid_pairs"}
    mean_ret = sum(a for a, _ in pairs) / len(pairs)
    mean_exp = sum(b for _, b in pairs) / len(pairs)
    if mean_exp <= 0:
        return {"sample_size": len(pairs),
                "exposure_adjusted_return": None,
                "mean_exposure": mean_exp,
                "reason": "zero_or_negative_mean_exposure"}
    return {"sample_size": len(pairs),
            "mean_period_return": mean_ret,
            "mean_exposure": mean_exp,
            "exposure_adjusted_return": mean_ret / mean_exp,
            "note": "per-period fractions; not annualized"}


def wilson_interval(wins, n, z=1.96):
    """95% Wilson score interval for a win rate — statistically
    justified only for binomial outcomes."""
    if n <= 0:
        return (None, None)
    p = wins / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def benchmark_relative(strategy_returns, benchmark_returns,
                       strategy_dates=None, benchmark_dates=None):
    """BT12/BT38 — alpha/beta vs benchmark. When verified trading
    dates are supplied, observations are aligned BY DATE (an
    intermediate missing session drops that pair, never shifts
    positions). Without dates, positional alignment is research-only
    and flagged."""
    s = [_f(x) for x in (strategy_returns or [])]
    b = [_f(x) for x in (benchmark_returns or [])]
    basis = "positional_research_only"
    if strategy_dates is not None or benchmark_dates is not None:
        if strategy_dates is None or benchmark_dates is None:
            return {"sample_size": 0, "alpha": None, "beta": None,
                    "excess_return_pct": None,
                    "error": "both_date_series_required"}
        # reject conflicting duplicate dates — never silently keep last
        def _map(xs, ds):
            m, conflicts = {}, set()
            for d, x in zip(ds, xs):
                k = str(d)[:10]
                if k in m and m[k] != x:
                    conflicts.add(k)
                m[k] = x
            return m, conflicts
        sm, sc = _map(s, strategy_dates)
        bm, bc = _map(b, benchmark_dates)
        conflicts = sc | bc
        if conflicts:
            return {"sample_size": 0, "alpha": None, "beta": None,
                    "excess_return_pct": None,
                    "error": "conflicting_duplicate_dates",
                    "conflict_dates": sorted(conflicts)}
        common = sorted(set(sm) & set(bm))
        pairs = [(sm[d], bm[d]) for d in common
                 if sm[d] is not None and bm[d] is not None]
        basis = "verified_date_alignment"
    else:
        if len(s) != len(b):
            return {"sample_size": 0, "alpha": None, "beta": None,
                    "excess_return_pct": None,
                    "error": "length_mismatch_positional_alignment_"
                             "unsafe"}
        pairs = [(x, y) for x, y in zip(s, b) if x is not None
                 and y is not None]
    if len(pairs) < 2:
        return {"sample_size": len(pairs), "alpha": None,
                "beta": None, "excess_return_pct": None,
                "alignment_basis": basis}
    ms = sum(p[0] for p in pairs) / len(pairs)
    mb = sum(p[1] for p in pairs) / len(pairs)
    cov = sum((x - ms) * (y - mb) for x, y in pairs)
    var = sum((y - mb) ** 2 for _, y in pairs)
    beta = cov / var if var else None
    alpha = ms - (beta or 0) * mb if beta is not None else None
    return {"sample_size": len(pairs),
            "alpha_per_period": alpha,
            "beta": beta,
            "excess_return_pct": (ms - mb) * 100,
            "alignment_basis": basis,
            "note": "per-period fractions; not annualized"}


def cost_sensitivity(returns, *, cost_grid_pct):
    """BT13 — net performance under alternative round-trip cost
    assumptions. returns are per-trade GROSS fractions."""
    r = [_f(x) for x in (returns or []) if _f(x) is not None]
    if not r:
        return {"sample_size": 0, "curve": []}
    curve = []
    for c in cost_grid_pct or []:
        cd = _f(c)
        if cd is None:
            continue
        net = [x - cd / 100.0 for x in r]
        wins = [x for x in net if x > 0]
        losses = [x for x in net if x < 0]
        gw, gl = sum(wins), -sum(losses)
        curve.append({
            "round_trip_cost_pct": cd,
            "net_expectancy_pct": sum(net) / len(net) * 100,
            "win_rate_pct": len(wins) / len(net) * 100,
            "profit_factor": (gw / gl) if gl > 0 else
                (None if gw == 0 else "infinity")})
    return {"sample_size": len(r), "curve": curve,
            "note": "gross returns minus flat round-trip cost"}


def evaluate_trades(trades, *, equity_curve=None, returns=None,
                    benchmark_returns=None, benchmark_dates=None,
                    strategy_dates=None,
                    periods_per_year=None,
                    start_date=None, end_date=None,
                    minimum_sample=MIN_SAMPLE_DEFAULT,
                    cost_grid_pct=None, execution_records=None):
    """BT09-BT13 — full metric set; JSON-safe output."""
    trades = list(trades or [])
    n = len(trades)
    frac = _rets(trades)
    wins = [r for r in frac if r > 0]
    losses = [r for r in frac if r < 0]
    gross_w, gross_l = sum(wins), -sum(losses)
    avg_w = sum(wins) / len(wins) if wins else None
    avg_l = sum(losses) / len(losses) if losses else None
    expectancy = sum(frac) / len(frac) if frac else None
    profit_factor = (gross_w / gross_l) if gross_l > 0 else (
        None if gross_w == 0 else "infinity")
    reasons = [str(t.get("exit_reason")) for t in trades
               if t.get("exit_reason") is not None]
    buy_trades = [t for t in trades if t.get("side") == "BUY"]
    sell_trades = [t for t in trades if t.get("side") in ("SELL", "EXIT")]
    hold_signals = [t for t in trades
                    if t.get("side") == "HOLD"
                    or str(t.get("signal_action", "")).upper() == "HOLD"]
    time_exit_trades = [t for t in trades
                        if str(t.get("exit_reason", "")).startswith(
                            "time_exit")]

    def _side_acc(ts):
        labelled = [t for t in ts if t.get("outcome") in
                    ("win", "loss", "hold")]
        if not labelled:
            return {"sample_size": 0, "accuracy_pct": None}
        correct = sum(1 for t in labelled
                      if (t.get("side") in ("BUY", "SELL")) ==
                      (t["outcome"] == "win"))
        return {"sample_size": len(labelled),
                "accuracy_pct": correct / len(labelled) * 100}

    def _hold_perf(ts):
        vals = [_f(t.get("net_return_pct")) for t in ts]
        vals = [v for v in vals if v is not None]
        return {"sample_size": len(vals),
                "avg_return_pct": (sum(vals) / len(vals))
                if vals else None}

    insufficient = n < minimum_sample or len(frac) < minimum_sample
    _mdd = max_drawdown_mtm(equity_curve)
    out = {
        "methodology_version": METHODOLOGY_VERSION,
        "sample_size": n,
        "valid_return_samples": len(frac),
        "missing_return_samples": n - len(frac),
        "minimum_sample": minimum_sample,
        "equity_completeness": (
            "complete" if equity_curve and all(
                _f(x) is not None for x in equity_curve)
            else ("incomplete" if equity_curve else "absent")),
        "insufficient_sample": insufficient,
        "win_rate_pct": (len(wins) / len(frac) * 100)
        if frac else None,
        "win_rate_ci95": wilson_interval(len(wins), len(frac)),
        "average_gain_pct": (avg_w * 100) if avg_w is not None else None,
        "average_loss_pct": (avg_l * 100) if avg_l is not None else None,
        "profit_factor": profit_factor,
        "expectancy_pct": (expectancy * 100)
        if expectancy is not None else None,
        "max_drawdown_pct": (_mdd * 100) if _mdd is not None else None,
        "drawdown_profile": drawdown_profile(equity_curve)
        if equity_curve else None,
        "annualized_volatility": annualized_volatility(
            returns if returns is not None else frac,
            periods_per_year=periods_per_year),
        "calmar_ratio": calmar_ratio(
            equity_curve, periods_per_year=periods_per_year,
            start_date=start_date, end_date=end_date)
        if equity_curve else None,
        "consecutive_streaks": consecutive_streaks(trades),
        "cagr": _clean(_cagr_report(
            equity_curve, periods_per_year=periods_per_year,
            start_date=start_date, end_date=end_date))
        if equity_curve else None,
        "sharpe": sharpe_ratio(
            returns if returns is not None else frac,
            periods_per_year=periods_per_year),
        "sortino": sortino_ratio(
            returns if returns is not None else frac,
            periods_per_year=periods_per_year),
        "reward_risk": (abs(avg_w / avg_l)
                        if avg_w is not None and avg_l not in
                        (None, 0) else None),
        "exit_hit_rates": {
            "target": reasons.count("target") / n if n else None,
            "stop": reasons.count("stop") / n if n else None,
            "time_exit": sum(1 for r in reasons
                             if r.startswith("time_exit")) / n
            if n else None,
        },
        "buy_accuracy": _side_acc(buy_trades),
        "sell_accuracy": _side_acc(sell_trades),
        "hold_performance": {
            "hold_signals": _hold_perf(hold_signals),
            "time_exit_trades": _hold_perf(time_exit_trades),
        },
        "benchmark_relative": benchmark_relative(
            returns if returns is not None else frac,
            benchmark_returns,
            strategy_dates=strategy_dates,
            benchmark_dates=benchmark_dates),
        "cost_sensitivity": cost_sensitivity(
            [v / 100.0 for v in
             (_f(t.get("gross_return_pct")) for t in trades)
             if v is not None],
            cost_grid_pct=cost_grid_pct)
        if cost_grid_pct else None,
        "turnover": turnover_metrics(
            execution_records if execution_records is not None
            else trades, equity_curve=equity_curve),
        "conventions": {
            "annualization": ("sharpe/sortino/volatility/cagr require "
                              "periods_per_year = VERIFIED observation "
                              "frequency; per-trade returns have "
                              "unknown frequency and are NOT "
                              "annualized (None) unless the caller "
                              "supplies periods_per_year or dates"),
            "cagr_basis": ("actual elapsed days/365.25 when "
                           "start_date+end_date supplied; else "
                           "observation count / periods_per_year"),
            "risk_free": ("default 0.0 per-period; caller must "
                          "supply a verified rate — never invented"),
            "undefined_denominators": ("zero variance, zero "
                                       "downside deviation, "
                                       "zero/negative equity, "
                                       "insufficient samples -> None "
                                       "(never fabricated)"),
            "win_definition": ("net_return_pct > 0; exactly 0 "
                               "excluded from win/loss counts"),
            "missing_returns": ("excluded from ALL denominators; "
                                "never counted as zero"),
            "benchmark": ("alpha/beta per-period fractions, not "
                          "annualized; date-aligned only when "
                          "verified dates supplied"),
        },
        "note": ("missing returns excluded from denominators; "
                 "insufficient_sample marks unreliable estimates; "
                 "synthetic fixtures are not real performance"),
    }
    return _clean(out)

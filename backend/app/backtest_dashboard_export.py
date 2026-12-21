"""Backtest -> application integration adapter (Agent 3, T04/T05).

Consumes AUTHORITATIVE engine outputs only — portfolio_ledger result
dicts and performance_analytics.evaluate_trades results — and emits the
research-dashboard/API contract: equity curve, drawdown, trade ledger,
win rate, profit factor, expectancy, avg gain/loss, reward/risk, max
drawdown, BUY/SELL accuracy, HOLD performance, exit hit rates, and
per-horizon/strategy/sector/regime breakdowns with coverage and
confidence restrictions.

Labels are mandatory and never upgraded:
  RESEARCH_ONLY           — synthetic or unauthenticated-research inputs
  BACKTEST_BLOCKED_DATA   — no certified canonical dataset admitted
  SYNTHETIC_TEST_PASS     — mechanics verified on fixtures only

This module never fabricates performance and never activates
production recommendations.
"""
from __future__ import annotations

import hashlib
import json

from . import performance_analytics as pa

METHODOLOGY_VERSION = "p3-backtest-app-integration-1.0.0"

# contract field order for stable serialization
DASHBOARD_FIELDS = (
    "methodology_version", "result_label",
    "equity_curve", "drawdown_series", "trade_ledger", "win_rate_pct",
    "win_rate_ci95", "profit_factor", "expectancy_pct",
    "average_gain_pct", "average_loss_pct", "reward_risk",
    "max_drawdown_pct", "cagr", "sharpe", "sortino",
    "buy_accuracy", "sell_accuracy", "hold_performance",
    "exit_hit_rates", "benchmark_relative", "benchmark_label",
    "by_horizon", "by_strategy", "by_sector",
    "by_regime", "data_coverage", "confidence_restrictions",
    "completed_trades", "unresolved_trades", "denominator_note",
    "result_sha256", "production_recommendations",
    "admitted_records",
)

# ISA-BT025 — supported market-regime classifications only
SUPPORTED_REGIMES = frozenset({
    "bull", "accumulation", "markup", "sideways",
    "distribution", "markdown", "correction"})


def _sha(obj):
    return hashlib.sha256(json.dumps(
        obj, sort_keys=True, default=str).encode()).hexdigest()


def _group_metrics(items, key):
    """Group trade dicts by a field and evaluate each group."""
    groups = {}
    for t in items or []:
        k = str(t.get(key) or "unknown")
        groups.setdefault(k, []).append(t)
    return {k: pa.evaluate_trades(v, minimum_sample=30)
            for k, v in sorted(groups.items())}


def build_dashboard_payload(*, ledger, trades, metrics=None,
                            benchmark_label=None,
                            result_label="RESEARCH_ONLY",
                            periods_per_year=None,
                            market_regime_of=None):
    """Assemble the dashboard/API payload from real engine outputs.

    ledger: portfolio_ledger result dict (equity_curve, events,
            positions, settlement fields).
    trades: completed-trade records with net_return_pct /
            gross_return_pct / side / exit_reason / horizon /
            strategy_id / sector / regime optional fields.
    metrics: optional precomputed evaluate_trades result; computed
            here when absent.
    """
    trades = list(trades or [])
    eq_curve = [e.get("equity") for e in
                (ledger or {}).get("equity_curve", [])]
    eq_dates = [e.get("date") for e in
                (ledger or {}).get("equity_curve", [])]
    # Metrics and every grouped breakdown use completed trades only.
    # Keep unresolved rows in the display ledger and separate count, never
    # allow their returns to affect denominators or performance statistics.
    completed = [t for t in trades
                 if t.get("exit_reason") not in (None, "censored")]
    unresolved = [t for t in trades
                  if t.get("exit_reason") in (None, "censored")]
    m = pa.evaluate_trades(
        completed, equity_curve=eq_curve, periods_per_year=periods_per_year)

    # drawdown series aligned to equity observations
    peak, drawdown_series = None, []
    for d, eq in zip(eq_dates, eq_curve):
        v = pa._f(eq)
        if v is None:
            drawdown_series.append({"date": d, "drawdown_pct": None})
            continue
        peak = v if peak is None else max(peak, v)
        dd = ((peak - v) / peak * 100) if peak else 0.0
        drawdown_series.append({"date": d, "drawdown_pct": dd})

    regime_of = market_regime_of or {}
    for t in trades:
        # ISA-BT025: only actual supported regime classifications are
        # used; missing or unrecognized evidence stays UNKNOWN — a
        # regime label is never inferred from price action here.
        rv = regime_of.get(t.get("symbol"), t.get("regime"))
        if isinstance(rv, dict):
            rv = rv.get("regime")
        rv = str(rv or "").strip().lower()
        t["regime"] = rv if rv in SUPPORTED_REGIMES else "unknown"

    payload = {
        "methodology_version": METHODOLOGY_VERSION,
        "result_label": result_label,
        "equity_curve": [{"date": d, "equity": e}
                         for d, e in zip(eq_dates, eq_curve)],
        "drawdown_series": drawdown_series,
        "trade_ledger": [{
            "symbol": t.get("symbol"), "side": t.get("side"),
            "entry_date": t.get("entry_date"),
            "exit_date": t.get("exit_date"),
            "exit_reason": t.get("exit_reason"),
            "net_return_pct": t.get("net_return_pct"),
            "gross_return_pct": t.get("gross_return_pct"),
            "horizon": t.get("horizon"),
            "strategy_id": t.get("strategy_id"),
            "sector": t.get("sector"), "regime": t.get("regime"),
            "outcome_status": ("completed" if t.get("exit_reason")
                               not in (None, "censored")
                               else "unresolved"),
        } for t in trades],
        "completed_trades": len(completed),
        "unresolved_trades": len(unresolved),
        "denominator_note": ("win-rate/expectancy denominators use "
                             "valid return samples only; unresolved "
                             "trades are excluded, never zero-filled"),
        "win_rate_pct": m.get("win_rate_pct"),
        "win_rate_ci95": m.get("win_rate_ci95"),
        "profit_factor": m.get("profit_factor"),
        "expectancy_pct": m.get("expectancy_pct"),
        "average_gain_pct": m.get("average_gain_pct"),
        "average_loss_pct": m.get("average_loss_pct"),
        "reward_risk": m.get("reward_risk"),
        "max_drawdown_pct": m.get("max_drawdown_pct"),
        "cagr": m.get("cagr"),
        "sharpe": m.get("sharpe"),
        "sortino": m.get("sortino"),
        "buy_accuracy": m.get("buy_accuracy"),
        "sell_accuracy": m.get("sell_accuracy"),
        "hold_performance": m.get("hold_performance"),
        "exit_hit_rates": m.get("exit_hit_rates"),
        "benchmark_relative": m.get("benchmark_relative"),
        "benchmark_label": benchmark_label,
        "by_horizon": _group_metrics(completed, "horizon"),
        "by_strategy": _group_metrics(completed, "strategy_id"),
        "by_sector": _group_metrics(completed, "sector"),
        "by_regime": _group_metrics(completed, "regime"),
        "data_coverage": {
            "equity_observations": len(eq_curve),
            "trades": len(trades),
            "symbols": len({t.get("symbol") for t in trades
                            if t.get("symbol")}),
            # Numeric curve completeness is not valuation completeness.
            "equity_completeness": m.get("equity_completeness"),
            "final_mark_certified": (ledger or {}).get("final_mark_certified"),
            "unmarked_positions": list((ledger or {}).get("final_unmarked_positions") or []),
            "unmarked_position_count": len((ledger or {}).get("final_unmarked_positions") or []),
            "valuation_completeness": (
                "complete" if (ledger or {}).get("final_mark_certified") is True
                and not (ledger or {}).get("final_unmarked_positions")
                else "incomplete" if (ledger or {}).get("final_mark_certified") is False
                or (ledger or {}).get("final_unmarked_positions")
                else "unknown"),
        },
        "confidence_restrictions": {
            "insufficient_sample": m.get("insufficient_sample"),
            "minimum_sample": m.get("minimum_sample"),
            "note": ("small samples are unreliable; simulated "
                     "resampling is not verified trading accuracy; "
                     "RESEARCH_ONLY results are not production "
                     "recommendations"),
        },
        "production_recommendations": False,
        "admitted_records": 0,
    }
    payload["result_sha256"] = _sha(
        {k: v for k, v in payload.items()
         if k != "result_sha256"})
    return {k: payload[k] for k in DASHBOARD_FIELDS}

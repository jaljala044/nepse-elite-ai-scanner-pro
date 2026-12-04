"""B07: Per-horizon performance reporting layer.

Horizons (trading sessions, NEPSE convention):
  T+2         3-5 sessions
  SWING       1-4 weeks   (~5-20 sessions)
  POSITIONAL  1-6 months  (~21-126 sessions)
  INVESTMENT  6-24 months (~126-504 sessions)

Inconsistent external definitions are documented in
``HORIZON_DEFINITIONS``; reports never aggregate across horizons.
Unresolved/censored trades are counted separately and never silently
classified as wins or losses.
"""
from __future__ import annotations

import json
import math
import statistics
from dataclasses import dataclass, field

HORIZONS = {
    "T+2": {"min_sessions": 3, "max_sessions": 5, "label": "3-5 trading sessions"},
    "SWING": {"min_sessions": 5, "max_sessions": 20, "label": "1-4 weeks"},
    "POSITIONAL": {"min_sessions": 21, "max_sessions": 126, "label": "1-6 months"},
    "INVESTMENT": {"min_sessions": 126, "max_sessions": 504, "label": "6-24 months"},
}


@dataclass
class Trade:
    symbol: str
    entry_date: str
    exit_date: str | None
    entry_price: float
    exit_price: float | None
    shares: float
    horizon: str
    status: str = "COMPLETED"  # COMPLETED | UNRESOLVED | CENSORED
    stop_price: float | None = None
    target_price: float | None = None
    stop_hit: bool | None = None
    target_hit: bool | None = None
    costs: float = 0.0  # round-trip transaction costs in account currency
    resolved_reason: str = ""

    @property
    def gross_return(self) -> float | None:
        if self.status != "COMPLETED" or self.exit_price is None:
            return None
        return (self.exit_price - self.entry_price) * self.shares

    @property
    def net_return(self) -> float | None:
        g = self.gross_return
        return None if g is None else g - self.costs


def _max_drawdown(equity_curve: list[float]) -> float:
    peak, mdd = (equity_curve[0] if equity_curve else 0.0), 0.0
    for v in equity_curve:
        peak = max(peak, v)
        mdd = max(mdd, (peak - v) / peak if peak else 0.0)
    return mdd


def horizon_report(trades: list[Trade], horizon: str,
                   *, confidence: str = "LOW") -> dict:
    """Compute the B07 metric set for one horizon only."""
    if horizon not in HORIZONS:
        raise ValueError(f"unknown horizon {horizon!r}; expected {sorted(HORIZONS)}")
    subset = [t for t in trades if t.horizon == horizon]
    completed = [t for t in subset if t.status == "COMPLETED"]
    unresolved = [t for t in subset if t.status != "COMPLETED"]

    nets = [t.net_return for t in completed if t.net_return is not None]
    wins = [r for r in nets if r > 0]
    losses = [r for r in nets if r <= 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    total_net = sum(nets)
    invested = sum(t.entry_price * t.shares for t in completed)

    durations = []
    for t in completed:
        if t.exit_date:
            durations.append(t.exit_date)  # caller may post-process

    equity, peak, mdd_curve = [], 0.0, []
    for r in nets:
        equity.append((equity[-1] if equity else 0.0) + r)
        mdd_curve.append(equity[-1])

    avg_win = statistics.mean(wins) if wins else 0.0
    avg_loss = statistics.mean(losses) if losses else 0.0
    rr = (avg_win / abs(avg_loss)) if avg_loss else None
    expectancy = statistics.mean(nets) if nets else None
    hit_t = sum(1 for t in completed if t.target_hit)
    hit_s = sum(1 for t in completed if t.stop_hit)

    n = len(completed)
    return {
        "horizon": horizon,
        "horizon_label": HORIZONS[horizon]["label"],
        "sample_size": len(subset),
        "completed_trades": n,
        "unresolved_trades": len(unresolved),
        "unresolved_by_status": _count(unresolved),
        "win_rate": (len(wins) / n) if n else None,
        "average_gain": avg_win if wins else None,
        "average_loss": avg_loss if losses else None,
        "net_return_total": total_net,
        "net_return_pct_of_invested": (total_net / invested) if invested else None,
        "profit_factor": (gross_profit / gross_loss) if gross_loss else None,
        "expectancy": expectancy,
        "max_drawdown": _max_drawdown(mdd_curve),
        "reward_risk": rr,
        "target_hit_rate": (hit_t / n) if n else None,
        "stop_hit_rate": (hit_s / n) if n else None,
        "transaction_costs_total": sum(t.costs for t in subset),
        "data_eligibility": "synthetic" if any(
            getattr(t, "synthetic", True) for t in subset) else "unverified",
        "confidence": confidence if n >= 30 else "INSUFFICIENT_SAMPLE",
        "small_sample_warning": n < 30,
    }


def _count(trades: list[Trade]) -> dict:
    out = {}
    for t in trades:
        out[t.status] = out.get(t.status, 0) + 1
    return out


def full_report(trades: list[Trade], *, label: str = "backtest",
                confidence: str = "LOW") -> dict:
    """Per-horizon reports; horizons are never merged."""
    return {
        "label": label,
        "synthetic": True,
        "horizons": {h: horizon_report(trades, h, confidence=confidence)
                     for h in HORIZONS},
        "methodology": "per-horizon only; unresolved trades excluded from "
                       "win/loss metrics and counted separately; "
                       "synthetic fixtures carry no historical claim",
    }


def to_json(report: dict) -> str:
    return json.dumps(report, indent=2, sort_keys=True, default=str)

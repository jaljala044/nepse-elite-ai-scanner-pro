"""Real historical backtest runner — consumes an Agent-8 canonical
release bundle through the certified-history consumer and replays
verified PIT signals across the four strategy horizons.

Fail-closed contract:
  - ``decision_cutoff`` is REQUIRED (point-in-time boundary).
  - Any consumer BLOCK (unsigned approval, payload mismatch,
    eligible_records=0, tampering) -> ``BLOCKED_EXTERNAL`` with the
    consumer's exact reasons; nothing is fabricated.
  - LOADED bars flow through ``bars_by_symbol`` into
    ``replay_strategy_horizon`` per horizon x partition.
  - Output is always research-labelled: ``production_promotion_
    allowed`` is False and ``admitted_records`` is 0.
"""
from __future__ import annotations

from typing import Any, Mapping
from datetime import datetime, timezone, date
from zoneinfo import ZoneInfo

from . import canonical_history_consumer as chc
from . import scanner_backtest as sbt
from .backtesting_engine import HORIZONS, METHODOLOGY_VERSION

RUNNER_VERSION = "a3-historical-backtest-runner-1.0.0"
DEFAULT_PARTITIONS = ("out_of_sample",)


def run_certified_historical_backtest(
        *, bundle_json, signals, decision_cutoff,
        repo_root=None, approval_path=None, keyring_path=None,
        horizons=None, partitions=DEFAULT_PARTITIONS,
        strategy_id="trend_momentum",
        round_trip_cost_pct="0.4", round_trip_slippage_pct="0.2",
        sellable_after_sessions=2, symbols=None,
        start_date=None, end_date=None, suspensions=None) -> dict[str, Any]:
    """Run the four-horizon research replay on certified bars.

    ``signals`` must already carry verified PIT provenance (the
    consumer does not mint signals). ``horizons`` defaults to all
    four engine horizons; ``partitions`` defaults to out_of_sample
    only — train/validation require explicit caller opt-in.
    """
    out: dict[str, Any] = {
        "runner_version": RUNNER_VERSION,
        "methodology_version": METHODOLOGY_VERSION,
        "status": "BLOCKED_EXTERNAL",
        "label": "HISTORICAL_RESEARCH",
        "production_promotion_allowed": False,
        "admitted_records": 0,
    }
    if not signals:
        out["reasons"] = ["verified_signals_required"]
        return out
    cutoff = chc._aware(decision_cutoff)
    if cutoff is None:
        out["reasons"] = ["decision_cutoff_missing_or_invalid"]
        return out
    if cutoff > datetime.now(timezone.utc):
        out["reasons"] = ["decision_cutoff_future"]
        return out
    market_cutoff_day = cutoff.astimezone(ZoneInfo("Asia/Kathmandu")).date()
    eligible_signals = []
    excluded_future_signals = 0
    for signal in signals:
        if not isinstance(signal, dict):
            eligible_signals.append(signal)  # engine reports malformed identity
            continue
        try:
            signal_day = date.fromisoformat(str(signal.get("decision_date")))
        except (TypeError, ValueError):
            eligible_signals.append(signal)  # engine reports invalid decision date
            continue
        signal_time = chc._aware(signal.get("decision_time"))
        if signal_day > market_cutoff_day or (signal_time and signal_time > cutoff):
            excluded_future_signals += 1
            continue
        eligible_signals.append(signal)
    if not eligible_signals:
        out["reasons"] = ["no_in_sample_signals_after_cutoff"]
        out["signals_excluded_after_cutoff"] = excluded_future_signals
        return out
    loaded = chc.load_certified_ohlcv_bars(
        bundle_json, repo_root=repo_root, approval_path=approval_path,
        keyring_path=keyring_path, symbols=symbols,
        start_date=start_date, end_date=end_date,
        decision_cutoff=decision_cutoff)
    if loaded.get("status") != "LOADED":
        out["reasons"] = list(loaded.get("reasons") or
                              ["certified_bars_unavailable"])
        out["consumer_verdict"] = loaded.get("verdict")
        out["consumer_status"] = loaded.get("status")
        return out
    bars_by = chc.bars_by_symbol(loaded)
    if not bars_by:
        out["reasons"] = ["no_eligible_bars_after_grouping"]
        return out
    results = []
    for horizon in (horizons or list(HORIZONS)):
        for part in partitions:
            res = sbt.replay_strategy_horizon(
                strategy_id=strategy_id, horizon=horizon,
                signals=eligible_signals, bars_by_symbol=bars_by,
                partition=part,
                round_trip_cost_pct=round_trip_cost_pct,
                round_trip_slippage_pct=round_trip_slippage_pct,
                sellable_after_sessions=sellable_after_sessions,
                suspensions=suspensions)
            res["bars_source"] = {
                "bundle": str(bundle_json),
                "consumer_status": loaded["status"],
                "bar_count": loaded.get("bar_count"),
                "quarantined_rows": loaded.get("quarantined_rows"),
                "result_label": loaded.get("result_label")}
            res["signals_excluded_after_cutoff"] = excluded_future_signals
            results.append(res)
    out.update({
        "signals_excluded_after_cutoff": excluded_future_signals,
        "status": "RESEARCH_COMPLETE",
        "horizon_results": results,
        "bars": {"bar_count": loaded.get("bar_count"),
                 "symbols": loaded.get("symbols"),
                 "date_range": loaded.get("date_range"),
                 "quarantined_rows": loaded.get("quarantined_rows")},
        "dataset_generation": loaded.get("verdict", {}).get(
            "bundle_id") or loaded.get("verdict", {}).get(
            "generation"),
        "note": ("research replay on certified bars only; "
                 "performance_claimed remains False per replay "
                 "contract; admitted_records=0"),
    })
    return out

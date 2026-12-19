"""Segmented backtest performance: horizon, sector and market regime.

Wraps ``performance_analytics.evaluate_trades`` per segment so results are
never aggregated across horizons, sectors or regimes. Segment labels are
caller-supplied metadata on each trade record; missing or blank labels are
reported as ``unclassified`` — never dropped and never imputed. Only
explicit ``status=COMPLETED`` rows enter completed-trade metrics;
unresolved, censored, missing-status and unknown-status rows are withheld.

Each segment report carries the BT09-BT13 trade-level metric set plus
caller-supplied context where provided. Drawdown/CAGR require an equity
curve; Sharpe/Sortino require periodic return observations. Benchmark
comparisons require date-aligned strategy and benchmark series. Segments
below ``minimum_sample`` are flagged via ``insufficient_sample``.

Research-only: synthetic or uncertified trades must never be presented as
real investment performance.
"""
from __future__ import annotations

from datetime import date
import math

from . import performance_analytics as pa

METHODOLOGY_VERSION = "p3-performance-segmentation-1.1.0"
DIMENSIONS = ("horizon", "sector", "market_regime")
UNCLASSIFIED = "unclassified"
COMPLETED_STATUSES = frozenset({"COMPLETED"})
UNRESOLVED_STATUSES = frozenset({"UNRESOLVED", "CENSORED"})


def _label(trade: dict, dimension: str) -> str:
    value = trade.get(dimension) if isinstance(trade, dict) else None
    if value is None:
        return UNCLASSIFIED
    text = str(value).strip()
    return text if text else UNCLASSIFIED


def _segment_trades(trades: list[dict], dimension: str) -> dict[str, list[dict]]:
    segments: dict[str, list[dict]] = {}
    for trade in trades:
        segments.setdefault(_label(trade, dimension), []).append(trade)
    return dict(sorted(segments.items()))


def segment_performance(trades: list[dict], *,
                        dimensions=DIMENSIONS,
                        minimum_sample: int = pa.MIN_SAMPLE_DEFAULT,
                        cost_grid_pct=None,
                        segment_context: dict | None = None) -> dict:
    """Evaluate trades independently per segment of each dimension.

    ``trades`` are mapping records compatible with
    ``performance_analytics.evaluate_trades`` (``net_return_pct``,
    ``gross_return_pct``, ``exit_reason``, ``side``, ``outcome`` ...)
    plus optional ``horizon``, ``sector`` and ``market_regime`` labels.
    Only explicit ``status=COMPLETED`` rows are eligible for metrics;
    ``UNRESOLVED``/``CENSORED`` are counted separately, and missing or
    unknown statuses are withheld. Context return/benchmark arrays must
    describe the completed-trade population for the segment.

    ``segment_context`` optionally maps ``"<dimension>:<label>"`` (e.g.
    ``"horizon:swing"``) to keyword arguments forwarded to
    ``evaluate_trades`` for that segment — ``equity_curve``, ``returns``,
    ``benchmark_returns``, ``benchmark_dates``, ``strategy_dates``,
    ``periods_per_year``, ``start_date``, ``end_date``. Drawdown/CAGR require
    an equity curve. Sharpe/Sortino require explicitly supplied periodic
    ``returns``. Benchmark comparisons require strategy and benchmark return
    series with matching per-series date arrays; missing dates suppress the
    comparison rather than falling back to positional pairing.

    Returns a deterministic report: one entry per requested dimension,
    segments sorted by label, each with the BT09-BT13 metric set.
    Segments below ``minimum_sample`` are flagged via the evaluator's
    ``insufficient_sample`` field; no metric is suppressed.
    """
    if not isinstance(trades, list):
        raise ValueError("trades must be a list")
    if not isinstance(dimensions, (list, tuple)) or not dimensions:
        raise ValueError("dimensions must be a non-empty list")
    unknown = sorted(set(dimensions) - set(DIMENSIONS))
    if unknown:
        raise ValueError(f"unknown segmentation dimensions: {', '.join(unknown)}")
    for trade in trades:
        if not isinstance(trade, dict):
            raise ValueError("every trade must be a mapping")
    context = segment_context or {}
    if not isinstance(context, dict):
        raise ValueError("segment_context must be a mapping")
    allowed_ctx = {"equity_curve", "returns", "benchmark_returns",
                   "benchmark_dates", "strategy_dates", "periods_per_year",
                   "start_date", "end_date"}
    for key, kwargs in context.items():
        if not isinstance(key, str) or ":" not in key:
            raise ValueError("segment_context keys must be 'dimension:label'")
        if not isinstance(kwargs, dict) or set(kwargs) - allowed_ctx:
            raise ValueError("segment_context values must map to "
                             "evaluate_trades keyword arguments")
        for field in ("returns", "strategy_dates", "benchmark_returns",
                      "benchmark_dates"):
            value = kwargs.get(field)
            if value is not None and not isinstance(value, (list, tuple)):
                raise ValueError(field + "_must_be_a_sequence")
        returns = kwargs.get("returns")
        strategy_dates = kwargs.get("strategy_dates")
        if (returns is not None and strategy_dates is not None and
                len(returns) != len(strategy_dates)):
            raise ValueError("strategy_returns_dates_length_mismatch")
        for field in ("strategy_dates", "benchmark_dates"):
            dates = kwargs.get(field)
            if dates is not None:
                for value in dates:
                    try:
                        parsed = date.fromisoformat(str(value))
                    except (TypeError, ValueError) as exc:
                        raise ValueError(field + "_contains_invalid_iso_date") from exc
                    if parsed.isoformat() != str(value):
                        raise ValueError(field + "_contains_invalid_iso_date")
        curve = kwargs.get("equity_curve")
        if curve is not None:
            if not isinstance(curve, (list, tuple)) or len(curve) < 2:
                raise ValueError("equity_curve_requires_at_least_two_points")
            numeric = []
            for value in curve:
                try:
                    number = float(value)
                except (TypeError, ValueError):
                    number = None
                numeric.append(number if number is not None and math.isfinite(number) else None)
            if numeric[0] is None or numeric[-1] is None:
                raise ValueError("equity_curve_requires_valid_endpoints")
            if any(value is None for value in numeric[1:-1]) and not (
                    kwargs.get("start_date") and kwargs.get("end_date")):
                raise ValueError("incomplete_undated_equity_curve_not_supported")
        benchmark_returns = kwargs.get("benchmark_returns")
        benchmark_dates = kwargs.get("benchmark_dates")
        if (benchmark_returns is not None and benchmark_dates is not None and
                len(benchmark_returns) != len(benchmark_dates)):
            raise ValueError("benchmark_returns_dates_length_mismatch")

    report = {
        "methodology_version": METHODOLOGY_VERSION,
        "status": "evaluated" if trades else "insufficient_sample",
        "total_trades": len(trades),
        "dimensions": {},
        "note": ("segments are evaluated independently and never merged; "
                 "unclassified holds trades missing the segment label; "
                 "synthetic fixtures are not real performance"),
    }
    for dimension in dimensions:
        segments = _segment_trades(trades, dimension)
        dim_report = {}
        for label, subset in segments.items():
            statuses = [
                str(t.get("status", "")).strip().upper()
                for t in subset
            ]
            completed = [
                trade for trade, status in zip(subset, statuses)
                if status in COMPLETED_STATUSES
            ]
            unresolved = sum(status in UNRESOLVED_STATUSES
                             for status in statuses)
            withheld_status = len(subset) - len(completed) - unresolved
            metric_context = dict(context.get(f"{dimension}:{label}", {}))
            # evaluate_trades otherwise falls back to per-trade returns for
            # Sharpe/Sortino. Those irregular trade observations are not a
            # periodic time series and must never be annualized using a caller
            # supplied frequency. An explicit empty series suppresses fallback;
            # callers must supply aligned periodic returns to qualify ratios.
            # Benchmark comparisons are valid only when both return series
            # carry their own date arrays. Suppress the evaluator's positional
            # research fallback for segmented reporting.
            if metric_context.get("benchmark_returns") is not None and (
                    metric_context.get("returns") is None or
                    metric_context.get("strategy_dates") is None or
                    metric_context.get("benchmark_dates") is None):
                metric_context.pop("benchmark_returns", None)
            if metric_context.get("returns") is None:
                metric_context["returns"] = []
                metric_context.pop("strategy_dates", None)
            incomplete_curve = False
            curve = metric_context.get("equity_curve")
            if curve is not None:
                incomplete_curve = any(
                    not math.isfinite(float(value))
                    for value in curve
                    if value is not None
                ) is False and False
                # A dated curve with interior missing/invalid observations can
                # still support endpoint CAGR, but not a trustworthy drawdown.
                converted = []
                for value in curve:
                    try:
                        number = float(value)
                    except (TypeError, ValueError):
                        number = None
                    converted.append(number if number is not None and math.isfinite(number) else None)
                incomplete_curve = any(value is None for value in converted)
            metrics = pa.evaluate_trades(
                completed,
                minimum_sample=minimum_sample,
                cost_grid_pct=cost_grid_pct,
                **metric_context)
            if incomplete_curve:
                metrics["max_drawdown_pct"] = None
                metrics["equity_completeness"] = "incomplete"
            dim_report[label] = {
                "trade_count": len(subset),
                "completed_trade_count": len(completed),
                "valid_return_samples": metrics["valid_return_samples"],
                "unresolved_or_censored": unresolved,
                "withheld_status_count": withheld_status,
                "metrics": metrics,
            }
        report["dimensions"][dimension] = {
            "segment_count": len(dim_report),
            "segments": dim_report,
        }
    return report

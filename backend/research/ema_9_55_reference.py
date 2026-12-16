"""Independent, research-only EMA9/EMA55 reference for issue #633.

This module is intentionally separate from production scoring and never emits BUY/SELL.
It requires explicit support and market-context attestations and leaves unspecified
volume, stop, target, R:R, gap and exit rules blocked.
"""
from __future__ import annotations

from datetime import date
from math import isfinite
from typing import Any, Iterable, Mapping, Sequence


BLOCKED_RULES = (
    "volume_threshold_and_illiquidity_exclusions",
    "gap_up_exclusion",
    "news_and_corporate_action_exclusions",
    "stop_loss_and_target",
    "minimum_reward_risk",
    "trailing_stop",
    "exit_rule",
)


def _number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(float(value)):
        raise ValueError(f"{field}_invalid")
    return float(value)


def validate_bars(
    rows: Sequence[Mapping[str, Any]],
    expected_sessions: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    if not isinstance(rows, (list, tuple)):
        raise ValueError("rows_invalid")
    normalized: list[dict[str, Any]] = []
    previous: date | None = None
    seen: set[str] = set()
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise ValueError(f"row_{index}_invalid")
        raw_date = row.get("date")
        if not isinstance(raw_date, str):
            raise ValueError(f"row_{index}_date_invalid")
        try:
            parsed = date.fromisoformat(raw_date)
        except ValueError as exc:
            raise ValueError(f"row_{index}_date_invalid") from exc
        if parsed.isoformat() != raw_date:
            raise ValueError(f"row_{index}_date_not_canonical")
        if raw_date in seen:
            raise ValueError("duplicate_session_date")
        if previous is not None and parsed <= previous:
            raise ValueError("session_dates_not_strictly_increasing")
        seen.add(raw_date)
        previous = parsed

        values = {name: _number(row.get(name), name) for name in ("open", "high", "low", "close", "volume")}
        if values["volume"] < 0:
            raise ValueError("volume_negative")
        if values["low"] > min(values["open"], values["close"]) or values["high"] < max(values["open"], values["close"]):
            raise ValueError("ohlc_geometry_invalid")
        if values["low"] > values["high"]:
            raise ValueError("ohlc_range_invalid")
        completed = row.get("completed")
        if not isinstance(completed, bool):
            raise ValueError("completed_flag_invalid")
        normalized.append({"date": raw_date, **values, "completed": completed})

    if expected_sessions is not None:
        expected = list(expected_sessions)
        if len(expected) != len(set(expected)):
            raise ValueError("expected_sessions_duplicate")
        if [row["date"] for row in normalized] != expected:
            raise ValueError("session_calendar_mismatch")
    return normalized


def ema(values: Sequence[float], period: int) -> list[float | None]:
    if isinstance(period, bool) or not isinstance(period, int) or period < 1:
        raise ValueError("period_invalid")
    output: list[float | None] = [None] * len(values)
    seed: list[float] = []
    current: float | None = None
    alpha = 2.0 / (period + 1.0)
    for index, raw in enumerate(values):
        value = _number(raw, "ema_value")
        if current is None:
            seed.append(value)
            if len(seed) == period:
                current = sum(seed) / period
                output[index] = current
        else:
            current = alpha * value + (1.0 - alpha) * current
            output[index] = current
    return output


def real_data_gate(manifest: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(manifest, Mapping):
        return {"status": "BLOCKED_REAL_DATA", "reason": "eligible_dataset_manifest_missing"}
    reviewed = manifest.get("reviewed_rows", 0)
    admitted = manifest.get("admitted_symbols", 0)
    certified = manifest.get("source_certified") is True
    if not certified or isinstance(reviewed, bool) or not isinstance(reviewed, int) or reviewed <= 0 or isinstance(admitted, bool) or not isinstance(admitted, int) or admitted <= 0:
        return {
            "status": "BLOCKED_REAL_DATA",
            "reason": "no_source_certified_reviewed_and_admitted_rows",
            "reviewed_rows": reviewed if isinstance(reviewed, int) else 0,
            "admitted_symbols": admitted if isinstance(admitted, int) else 0,
        }
    return {"status": "ELIGIBLE_DATA_MANIFEST_PRESENT", "reviewed_rows": reviewed, "admitted_symbols": admitted}


def net_return_after_costs(
    entry_price: float,
    exit_price: float,
    *,
    fee_bps_per_side: float,
    slippage_bps_per_side: float,
    sell_tax_bps: float,
) -> float:
    """Transparent arithmetic only; no default NEPSE fee/tax assumptions are embedded."""
    entry = _number(entry_price, "entry_price")
    exit_ = _number(exit_price, "exit_price")
    fee = _number(fee_bps_per_side, "fee_bps_per_side")
    slip = _number(slippage_bps_per_side, "slippage_bps_per_side")
    tax = _number(sell_tax_bps, "sell_tax_bps")
    if entry <= 0 or exit_ <= 0 or min(fee, slip, tax) < 0:
        raise ValueError("cost_model_input_invalid")
    buy_factor = 1.0 + (fee + slip) / 10_000.0
    sell_factor = 1.0 - (fee + slip + tax) / 10_000.0
    if sell_factor <= 0:
        raise ValueError("sell_costs_exceed_proceeds")
    return (exit_ * sell_factor) / (entry * buy_factor) - 1.0


def evaluate_candidate(
    rows: Sequence[Mapping[str, Any]],
    *,
    support_level: float | None,
    sideways_market_confirmed: bool | None,
    not_near_resistance: bool | None,
    expected_sessions: Sequence[str] | None = None,
    minimum_support_distance_pct: float = 2.0,
    maximum_support_distance_pct: float = 3.0,
) -> dict[str, Any]:
    minimum_distance = _number(minimum_support_distance_pct, "minimum_support_distance_pct")
    maximum_distance = _number(maximum_support_distance_pct, "maximum_support_distance_pct")
    if minimum_distance < 0 or maximum_distance < minimum_distance:
        raise ValueError("support_distance_range_invalid")
    bars = validate_bars(rows, expected_sessions)
    if not bars:
        return {"status": "NO_TRADE", "reason": "no_observed_daily_bars", "blocked_rules": list(BLOCKED_RULES)}

    closes = [row["close"] for row in bars]
    ema9 = ema(closes, 9)
    ema55 = ema(closes, 55)
    crossovers = [
        index for index in range(1, len(bars))
        if ema9[index - 1] is not None and ema55[index - 1] is not None
        and ema9[index] is not None and ema55[index] is not None
        and ema9[index - 1] <= ema55[index - 1] and ema9[index] > ema55[index]
    ]
    if not crossovers:
        return {"status": "NO_TRADE", "reason": "bullish_ema9_ema55_crossover_not_observed", "blocked_rules": list(BLOCKED_RULES)}

    crossover_index = crossovers[-1]
    completed_indices = [i for i, row in enumerate(bars) if row["completed"]]
    if not completed_indices:
        return {"status": "NO_TRADE", "reason": "no_completed_confirmation_candle", "blocked_rules": list(BLOCKED_RULES)}
    confirmation_index = completed_indices[-1]
    if confirmation_index <= crossover_index:
        return {"status": "NO_TRADE", "reason": "confirmation_must_follow_crossover", "crossover_date": bars[crossover_index]["date"], "blocked_rules": list(BLOCKED_RULES)}
    if ema9[confirmation_index] is None or ema55[confirmation_index] is None or ema9[confirmation_index] <= ema55[confirmation_index]:
        return {"status": "NO_TRADE", "reason": "ema9_no_longer_above_ema55", "crossover_date": bars[crossover_index]["date"], "confirmation_date": bars[confirmation_index]["date"], "blocked_rules": list(BLOCKED_RULES)}
    if bars[confirmation_index]["close"] <= ema9[confirmation_index]:
        return {"status": "NO_TRADE", "reason": "latest_completed_candle_not_above_ema9", "crossover_date": bars[crossover_index]["date"], "confirmation_date": bars[confirmation_index]["date"], "blocked_rules": list(BLOCKED_RULES)}

    if support_level is None:
        return {"status": "BLOCKED_SUPPORT_UNCONFIRMED", "reason": "support_zone_requires_user_marking", "crossover_date": bars[crossover_index]["date"], "confirmation_date": bars[confirmation_index]["date"], "blocked_rules": list(BLOCKED_RULES)}
    support = _number(support_level, "support_level")
    if support <= 0:
        raise ValueError("support_level_invalid")
    if sideways_market_confirmed is not True or not_near_resistance is not True:
        return {"status": "BLOCKED_MARKET_CONTEXT", "reason": "sideways_and_not_near_resistance_require_explicit_confirmation", "blocked_rules": list(BLOCKED_RULES)}

    next_index = confirmation_index + 1
    if next_index >= len(bars):
        return {"status": "ENTRY_PENDING_NEXT_SESSION", "crossover_date": bars[crossover_index]["date"], "confirmation_date": bars[confirmation_index]["date"], "blocked_rules": list(BLOCKED_RULES)}
    entry_price = bars[next_index]["open"]
    distance = (entry_price - support) / support * 100.0
    if distance < minimum_distance or distance > maximum_distance:
        return {
            "status": "NO_TRADE",
            "reason": "next_session_open_outside_support_proximity",
            "support_distance_pct": distance,
            "entry_date": bars[next_index]["date"],
            "blocked_rules": list(BLOCKED_RULES),
        }
    return {
        "status": "BLOCKED_INCOMPLETE_STRATEGY",
        "core_rule_status": "PASS",
        "decision": "NO_TRADE_AUTHORIZATION",
        "crossover_date": bars[crossover_index]["date"],
        "confirmation_date": bars[confirmation_index]["date"],
        "entry_date": bars[next_index]["date"],
        "entry_reference_price": entry_price,
        "support_level": support,
        "support_distance_pct": distance,
        "ema9": ema9[confirmation_index],
        "ema55": ema55[confirmation_index],
        "blocked_rules": list(BLOCKED_RULES),
        "real_data_status": "SYNTHETIC_FIXTURE_ONLY",
    }

"""Evidence-bound research trade-plan builder (T09).

Produces plan geometry only — entry/add-on/exit zones, structural stop,
invalidation conditions, T1–T3 objectives, support/resistance, liquidity
sides, demand/supply zones, gross and cost-adjusted reward/risk and
optional position sizing. Every price input must be explicitly supplied
and finite; unavailable inputs produce unavailable outputs, never
fabricated levels. Output is research-only: no orders, fills, or
production recommendations.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_FLOOR
from typing import Any

HORIZONS = ("t_plus_2", "swing", "positional")
MIN_GROSS_RR = Decimal("2")


def _decimal(value: Any, field: str, *, positive: bool = False) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"invalid_{field}") from None
    if not number.is_finite() or (positive and number <= 0):
        raise ValueError(f"invalid_{field}")
    return number


def _zone(value: Any, field: str) -> dict | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError(f"invalid_{field}")
    low = _decimal(value.get("low"), f"{field}_low", positive=True)
    high = _decimal(value.get("high"), f"{field}_high", positive=True)
    if low > high:
        raise ValueError(f"{field}_inverted")
    return {"low": low, "high": high}


def _level_list(value: Any, field: str) -> list[dict]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"invalid_{field}")
    out = []
    for item in value:
        if isinstance(item, dict):
            out.append({"price": _decimal(item.get("price"),
                                          f"{field}_price", positive=True),
                        "kind": item.get("kind")})
        else:
            out.append({"price": _decimal(item, f"{field}_price",
                                           positive=True), "kind": None})
    return sorted(out, key=lambda x: x["price"])


def build_trade_plan(plan: dict, *, horizon: str,
                     eligible: bool = False,
                     cost_model: dict | None = None,
                     sizing: dict | None = None,
                     liquidity_participation_cap_pct: Decimal | None = None,
                     ) -> dict:
    """Build a research-only plan from explicit evidence-bound inputs.

    ``plan`` keys: ``entry_zone`` ({low,high}), ``structural_stop``,
    ``targets`` (list of prices or {price,kind} up to T3), optional
    ``add_on_zone``, ``support_levels``, ``resistance_levels``,
    ``buy_side_liquidity``, ``sell_side_liquidity``, ``demand_zones``,
    ``supply_zones``, ``invalidation_conditions`` (non-empty list),
    ``evidence`` ({level_status, evidence_dates}).

    ``cost_model``: {commission_pct, slippage_pct} decimals in percent.
    ``sizing``: {equity, risk_pct} — position size = equity*risk_pct /
    (entry_mid - stop), capped by liquidity participation when supplied.
    """
    base = {"horizon": horizon, "status": "unavailable",
            "classification": "research_trade_plan",
            "plan": None, "reasons": [], "research_only": True,
            "production_eligible": False, "probability": None}
    if horizon not in HORIZONS:
        return {**base, "reasons": ["unsupported_horizon"]}
    if not isinstance(plan, dict):
        return {**base, "reasons": ["plan_input_missing"]}
    if not eligible:
        return {**base, "status": "eligibility_unverified",
                "reasons": ["upstream_horizon_eligibility_not_verified"]}

    reasons: list[str] = []
    try:
        entry = _zone(plan.get("entry_zone"), "entry_zone")
        if entry is None:
            raise ValueError("missing_entry_zone")
        add_on = _zone(plan.get("add_on_zone"), "add_on_zone")
        stop = _decimal(plan.get("structural_stop"), "structural_stop",
                        positive=True)
        if stop >= entry["low"]:
            raise ValueError("stop_not_below_entry_zone")
        raw_targets = plan.get("targets")
        if not isinstance(raw_targets, list) or not raw_targets:
            raise ValueError("missing_targets")
        targets = _level_list(raw_targets, "targets")[:3]
        if len(targets) < 1 or targets[0]["price"] <= entry["high"]:
            raise ValueError("targets_not_above_entry_zone")
        invalidation = plan.get("invalidation_conditions")
        if not isinstance(invalidation, list) or not invalidation or \
                any(not isinstance(x, str) or not x.strip()
                    for x in invalidation):
            raise ValueError("missing_invalidation_conditions")
        evidence = plan.get("evidence")
        if not isinstance(evidence, dict) or \
                evidence.get("level_status") != "inferred_chart_level" or \
                not evidence.get("evidence_dates"):
            raise ValueError("level_provenance_missing")
    except ValueError as exc:
        return {**base, "reasons": [str(exc).removeprefix("invalid_")]}

    mid = (entry["low"] + entry["high"]) / 2
    risk = mid - stop
    gross_rr = [(t["price"] - mid) / risk for t in targets]
    first_rr = gross_rr[0]
    if first_rr < MIN_GROSS_RR:
        return {**base, "status": "insufficient_reward_risk",
                "reasons": [f"first_target_gross_rr_{first_rr:.2f}_below_2"]}

    # Cost-adjusted reward/risk when a cost model is supplied.
    net_rr = None
    cost_status = "unavailable"
    if cost_model is not None:
        try:
            commission = _decimal(cost_model.get("commission_pct"),
                                  "commission_pct") / 100
            slippage = _decimal(cost_model.get("slippage_pct"),
                                "slippage_pct") / 100
            cost_frac = commission + slippage
            net_rr = float(first_rr - (2 * cost_frac * mid) / risk)
            cost_status = "applied"
        except (ValueError, KeyError, TypeError):
            cost_status = "invalid_cost_model"

    # Position sizing — only when explicitly supplied.
    sizing_out = {"status": "unavailable"}
    if sizing is not None:
        try:
            equity = _decimal(sizing.get("equity"), "sizing_equity",
                              positive=True)
            risk_pct = _decimal(sizing.get("risk_pct"), "sizing_risk_pct") \
                / 100
            qty = (equity * risk_pct / risk).to_integral_value(
                rounding=ROUND_FLOOR)
            notional = qty * mid
            cap_qty = None
            if liquidity_participation_cap_pct is not None and \
                    plan.get("median_turnover") is not None:
                turnover = _decimal(plan.get("median_turnover"),
                                    "median_turnover", positive=True)
                cap_qty = (turnover * liquidity_participation_cap_pct / 100
                           / mid).to_integral_value(rounding=ROUND_FLOOR)
                qty = min(qty, cap_qty)
                notional = qty * mid
            sizing_out = {
                "status": "computed",
                "quantity": str(int(qty)),
                "risk_amount": str(equity * risk_pct),
                "notional": str(notional),
                "liquidity_capped": cap_qty is not None and qty == cap_qty,
            }
        except (ValueError, KeyError, TypeError, ArithmeticError):
            sizing_out = {"status": "unavailable",
                          "reason": "sizing_inputs_invalid"}

    support = _level_list(plan.get("support_levels"), "support_levels")
    resistance = _level_list(plan.get("resistance_levels"),
                             "resistance_levels")
    buy_side = _level_list(plan.get("buy_side_liquidity"),
                           "buy_side_liquidity")
    sell_side = _level_list(plan.get("sell_side_liquidity"),
                            "sell_side_liquidity")
    demand = _level_list(plan.get("demand_zones"), "demand_zones") \
        if plan.get("demand_zones") is not None else None
    supply = _level_list(plan.get("supply_zones"), "supply_zones") \
        if plan.get("supply_zones") is not None else None

    labels = ["T1", "T2", "T3"]
    objectives = [{"label": labels[i], "price": str(t["price"]),
                   "kind": t.get("kind"),
                   "reward_risk": str(round(float(rr), 3))}
                  for i, (t, rr) in enumerate(zip(targets, gross_rr))]

    plan_out = {
        "entry_zone": {"low": str(entry["low"]), "high": str(entry["high"])},
        "entry_mid": str(mid),
        "add_on_zone": ({"low": str(add_on["low"]),
                         "high": str(add_on["high"])} if add_on else None),
        "structural_stop": str(stop),
        "invalidation_conditions": list(invalidation),
        "objectives": objectives,
        "support_levels": [str(x["price"]) for x in support],
        "resistance_levels": [str(x["price"]) for x in resistance],
        "buy_side_liquidity": [str(x["price"]) for x in buy_side],
        "sell_side_liquidity": [str(x["price"]) for x in sell_side],
        "demand_zones": demand, "supply_zones": supply,
        "gross_reward_risk_first_target": str(round(float(first_rr), 3)),
        "cost_adjusted_reward_risk": (str(round(net_rr, 3))
                                    if net_rr is not None else None),
        "cost_model_status": cost_status,
        "position_sizing": sizing_out,
        "level_status": evidence["level_status"],
        "evidence_dates": sorted(set(evidence["evidence_dates"])),
    }
    return {
        **base,
        "status": "plan_ready",
        "reasons": ["geometry_valid", "evidence_levels_attributed",
                    "minimum_gross_reward_risk_met"],
        "plan": plan_out,
        "limitations": [
            "Research geometry only; not an order, fill or recommendation",
            "Levels are inferred chart levels, not verified order-book data",
            "Position sizing is descriptive; no execution or settlement "
            "verification is implied",
        ],
    }

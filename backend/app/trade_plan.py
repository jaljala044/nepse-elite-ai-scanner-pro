"""Evidence-bound research trade-plan builder (T09, hardened T04–T06).

Produces plan geometry only — entry/add-on/exit zones, structural stop,
invalidation conditions, T1–T3 objectives, support/resistance, liquidity
sides, demand/supply zones, gross and cost-adjusted reward/risk and
optional capital-constrained sizing. Every price input must be explicitly
supplied and finite; unavailable inputs produce unavailable outputs,
never fabricated levels. Reward/risk is validated at the least favorable
supported entry (top of the entry zone, or top of the add-on zone when
present). Output is research-only: no orders, fills, or production
recommendations.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_FLOOR
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction
from typing import Any
import re

HORIZONS = ("t_plus_2", "swing", "positional", "investment")
MIN_GROSS_RR = Decimal("2")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_MAX_COST_PCT = Decimal("10")  # per-component cap, percent units


def _decimal(value: Any, field: str, *, positive: bool = False,
             signed: bool = False, allow_zero: bool = True) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"invalid_{field}") from None
    if (not number.is_finite()
            or number.adjusted() > 1000 or number.adjusted() < -1000
            or (positive and number <= 0)
            or (not signed and not allow_zero and number < 0)
            or (not signed and number < 0)):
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


_PROVENANCE_KEYS = ("kind", "evidence_date", "source_id", "rationale",
                    "label", "note")


def _cutoff_day(as_of: str | None) -> date | None:
    if as_of is None:
        return None
    if not isinstance(as_of, str):
        raise ValueError("invalid_as_of")
    try:
        cutoff = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
        if cutoff.tzinfo is None or cutoff.utcoffset() is None:
            raise ValueError
        return cutoff.astimezone(timezone(timedelta(hours=5, minutes=45))).date()
    except (TypeError, ValueError, OverflowError):
        raise ValueError("invalid_as_of") from None


def _percent_cap(value: Any, field: str) -> Decimal:
    percent = _decimal(value, field)
    if percent < 0 or percent > 100:
        raise ValueError(f"{field}_out_of_range")
    return percent


def _floor_ratio(numerator: Decimal, denominator: Decimal) -> int:
    """Floor an exact Decimal ratio without context-rounded division."""
    if numerator < 0 or denominator <= 0:
        raise ValueError("invalid_quantity_ratio")
    return Fraction(numerator) // Fraction(denominator)


def _evidence_records_valid(value: Any, *, cutoff: datetime,
                            cutoff_day: date) -> bool:
    if not isinstance(value, list) or not value:
        return False
    for item in value:
        if not isinstance(item, dict):
            return False
        if any(not isinstance(item.get(key), str) or not item[key].strip()
               for key in ("record_id", "source_id", "schema_version",
                           "record_type", "available_at", "session_date")):
            return False
        if not isinstance(item.get("payload_sha256"), str) or not _SHA256.fullmatch(item["payload_sha256"]):
            return False
        try:
            available = datetime.fromisoformat(item["available_at"].replace("Z", "+00:00"))
            session = date.fromisoformat(item["session_date"])
            if (available.tzinfo is None or available.utcoffset() is None
                    or available.astimezone(timezone.utc) > cutoff.astimezone(timezone.utc)
                    or session.isoformat() != item["session_date"]
                    or session > cutoff_day):
                return False
        except (TypeError, ValueError, OverflowError):
            return False
    return True


def _meets_minimum_gross_rr(target: Decimal, entry: Decimal,
                            stop: Decimal) -> bool:
    risk = Fraction(entry) - Fraction(stop)
    return (risk > 0 and Fraction(target) - Fraction(entry)
            >= Fraction(MIN_GROSS_RR) * risk)


def _level_list(value: Any, field: str, *, strict: bool,
                cutoff_day: date | None = None) -> tuple[list[dict], int]:
    """Parse a level list. Strict lists raise on malformed input; optional
    lists drop malformed entries and return a dropped-count instead."""
    if value is None:
        return [], 0
    if not isinstance(value, list):
        if strict:
            raise ValueError(f"invalid_{field}")
        return [], 1
    out: list[dict] = []
    dropped = 0
    for item in value:
        try:
            if isinstance(item, dict):
                entry = {"price": _decimal(item.get("price"),
                                           f"{field}_price",
                                           positive=True)}
                for key in _PROVENANCE_KEYS:
                    if item.get(key) is not None:
                        entry[key] = item[key]
                if "evidence_date" in entry and cutoff_day is not None:
                    evidence_date = entry["evidence_date"]
                    if not isinstance(evidence_date, str):
                        raise ValueError(f"{field}_evidence_date_invalid")
                    try:
                        parsed_evidence_date = date.fromisoformat(evidence_date)
                    except ValueError:
                        raise ValueError(f"{field}_evidence_date_invalid") from None
                    if parsed_evidence_date.isoformat() != evidence_date:
                        raise ValueError(f"{field}_evidence_date_invalid")
                    if parsed_evidence_date > cutoff_day:
                        raise ValueError(f"{field}_evidence_date_after_cutoff")
            else:
                entry = {"price": _decimal(item, f"{field}_price",
                                           positive=True)}
            out.append(entry)
        except ValueError:
            if strict:
                raise
            dropped += 1
    out.sort(key=lambda x: x["price"])
    return out, dropped


def _cost_fractions(cost_model: dict | None) -> tuple[Decimal, Decimal] | str:
    """Return (buy_cost_frac, sell_cost_frac) or an error string.

    Parse percentages before scaling them to fractions. This keeps the
    configured 0..10 percent boundary exact, including very large exponents.
    """
    if cost_model is None:
        return "unavailable"
    if not isinstance(cost_model, dict):
        return "invalid_cost_model"

    raw_values = {
        "commission": cost_model.get("commission_pct"),
        "slippage": cost_model.get("slippage_pct"),
        "stt": (cost_model.get("stt_pct")
                if cost_model.get("stt_pct") is not None else "0"),
        "other": (cost_model.get("other_cost_pct")
                  if cost_model.get("other_cost_pct") is not None else "0"),
    }
    percentages = {}
    for name, raw in raw_values.items():
        try:
            pct = Decimal(str(raw))
        except (InvalidOperation, TypeError, ValueError):
            return "invalid_cost_parameters"
        if not pct.is_finite():
            return "invalid_cost_parameters"
        if pct < 0 or pct > _MAX_COST_PCT:
            return f"invalid_cost_parameters:{name}_out_of_range"
        if pct != 0 and (pct.adjusted() > 1000 or pct.adjusted() < -1000):
            return "invalid_cost_parameters"
        percentages[name] = pct

    commission = percentages["commission"] / 100
    slippage = percentages["slippage"] / 100
    stt = percentages["stt"] / 100
    other = percentages["other"] / 100
    buy_frac = commission + slippage
    sell_frac = commission + slippage + stt + other
    if buy_frac <= 0 and sell_frac <= 0:
        return "invalid_cost_parameters:all_zero"
    return buy_frac, sell_frac

def build_trade_plan(plan: dict, *, horizon: str,
                     eligible: bool = False,
                     as_of: str | None = None,
                     cost_model: dict | None = None,
                     sizing: dict | None = None,
                     liquidity_participation_cap_pct: Decimal | None = None,
                     max_position_pct_of_equity: Decimal = Decimal("25"),
                     max_total_exposure_pct_of_equity: Decimal = Decimal("100"),
                     ) -> dict:
    """Build a research-only plan from explicit evidence-bound inputs.

    ``plan`` keys: ``entry_zone`` ({low,high}), ``structural_stop``,
    ``targets`` (list of prices or {price,kind,rationale,...} up to T3),
    optional ``add_on_zone``, ``exit_zone``, ``support_levels``,
    ``resistance_levels``, ``buy_side_liquidity``, ``sell_side_liquidity``,
    ``demand_zones``, ``supply_zones``, ``invalidation_conditions``
    (non-empty list), ``evidence`` ({level_status, evidence_dates}),
    optional ``rationale``/``thesis`` strings.

    ``cost_model``: see ``_cost_fractions``. Invalid supplied parameters
    make the whole plan unavailable — costs are never silently dropped.

    ``sizing``: {equity, risk_pct, addon_risk_pct?} — position size is
    constrained by risk budget, per-position and total-exposure
    concentration caps, cumulative add-on stop risk and the liquidity
    participation cap. Unsupported sizing inputs yield
    ``position_sizing.status == "unavailable"`` and never an actionable
    quantity.
    """
    base = {"horizon": horizon, "status": "unavailable",
            "classification": "research_trade_plan",
            "plan": None, "reasons": [], "research_only": True,
            "production_eligible": False, "actionable": False,
            "probability": None}
    if horizon not in HORIZONS:
        return {**base, "reasons": ["unsupported_horizon"]}
    if not isinstance(plan, dict):
        return {**base, "reasons": ["plan_input_missing"]}
    if not eligible:
        return {**base, "status": "eligibility_unverified",
                "reasons": ["upstream_horizon_eligibility_not_verified"]}
    if not isinstance(as_of, str) or not as_of.strip():
        return {**base, "reasons": ["decision_cutoff_required"]}
    try:
        cutoff_instant = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
        if cutoff_instant.tzinfo is None or cutoff_instant.utcoffset() is None:
            raise ValueError
        cutoff_instant = cutoff_instant.astimezone(timezone.utc)
        cutoff_day = cutoff_instant.astimezone(
            timezone(timedelta(hours=5, minutes=45))).date()
    except (TypeError, ValueError, OverflowError):
        return {**base, "reasons": ["invalid_as_of"]}

    # Investment plans require source-bound, point-in-time fundamental,
    # valuation and risk records; a status label alone is insufficient.
    if horizon == "investment":
        fund = plan.get("fundamental_valuation_evidence")
        risk = plan.get("risk_evidence")
        fund_ok = (isinstance(fund, dict) and fund.get("status") == "verified"
                   and isinstance(fund.get("metrics"), dict) and bool(fund["metrics"])
                   and _evidence_records_valid(fund.get("evidence_records"),
                                               cutoff=cutoff_instant,
                                               cutoff_day=cutoff_day))
        risk_status = risk.get("status") if isinstance(risk, dict) else None
        risk_ok = (isinstance(risk, dict) and isinstance(risk_status, str)
                   and risk_status in {"verified", "observed"}
                   and _evidence_records_valid(risk.get("evidence_records"),
                                               cutoff=cutoff_instant,
                                               cutoff_day=cutoff_day))
        if not (fund_ok and risk_ok):
            return {**base,
                    "reasons": ["investment_requires_verified_"
                                "fundamental_valuation_and_risk_evidence"]}

    reasons: list[str] = []
    dropped: dict[str, int] = {}
    try:
        cutoff_day = _cutoff_day(as_of)
        max_position_pct = _percent_cap(
            max_position_pct_of_equity, "max_position_pct_of_equity")
        max_exposure_pct = _percent_cap(
            max_total_exposure_pct_of_equity, "max_total_exposure_pct_of_equity")
        liquidity_cap_pct = (
            _percent_cap(liquidity_participation_cap_pct,
                         "liquidity_participation_cap_pct")
            if liquidity_participation_cap_pct is not None else None
        )
        entry = _zone(plan.get("entry_zone"), "entry_zone")
        if entry is None:
            raise ValueError("missing_entry_zone")
        add_on_raw = plan.get("add_on_zone")
        try:
            add_on = _zone(add_on_raw, "add_on_zone")
        except ValueError:
            add_on = None
            dropped["add_on_zone"] = 1
        if add_on is not None and add_on["low"] <= entry["high"]:
            # Add-ons must be above the initial entry zone to add exposure.
            dropped["add_on_zone"] = dropped.get("add_on_zone", 0) + 1
            add_on = None
        try:
            exit_zone = _zone(plan.get("exit_zone"), "exit_zone")
        except ValueError:
            exit_zone = None
            dropped["exit_zone"] = 1
        if exit_zone is not None and exit_zone["low"] < entry["high"]:
            dropped["exit_zone"] = dropped.get("exit_zone", 0) + 1
            exit_zone = None
        stop = _decimal(plan.get("structural_stop"), "structural_stop",
                        positive=True)
        if stop >= entry["low"]:
            raise ValueError("stop_not_below_entry_zone")
        raw_targets = plan.get("targets")
        if not isinstance(raw_targets, list) or not raw_targets:
            raise ValueError("missing_targets")
        targets, dropped_t = _level_list(
            raw_targets, "targets", strict=True, cutoff_day=cutoff_day)
        dropped["targets"] = dropped.get("targets", 0) + dropped_t
        targets = targets[:3]
        prices = [t["price"] for t in targets]
        if any(p <= entry["high"] for p in prices):
            raise ValueError("targets_not_above_entry_zone")
        if prices != sorted(set(prices)):
            raise ValueError("targets_not_strictly_increasing")
        invalidation = plan.get("invalidation_conditions")
        if not isinstance(invalidation, list) or not invalidation or \
                any(not isinstance(x, str) or not x.strip()
                    for x in invalidation):
            raise ValueError("missing_invalidation_conditions")
        evidence = plan.get("evidence")
        raw_evidence_dates = (evidence.get("evidence_dates")
                              if isinstance(evidence, dict) else None)
        if (not isinstance(evidence, dict)
                or evidence.get("level_status") != "inferred_chart_level"
                or not isinstance(raw_evidence_dates, list)
                or not raw_evidence_dates
                or not _evidence_records_valid(evidence.get("evidence_records"),
                                               cutoff=cutoff_instant,
                                               cutoff_day=cutoff_day)):
            raise ValueError("level_provenance_missing")
        validated_evidence_dates = []
        for raw_date in raw_evidence_dates:
            if not isinstance(raw_date, str):
                raise ValueError("evidence_dates_invalid")
            try:
                parsed_date = date.fromisoformat(raw_date)
            except ValueError:
                raise ValueError("evidence_dates_invalid") from None
            if parsed_date.isoformat() != raw_date:
                raise ValueError("evidence_dates_invalid")
            validated_evidence_dates.append(parsed_date)
        if cutoff_day is not None and any(
                day > cutoff_day for day in validated_evidence_dates):
            raise ValueError("evidence_dates_after_cutoff")
    except ValueError as exc:
        return {**base, "reasons": [str(exc).removeprefix("invalid_")]}

    # Optional level lists: malformed entries are dropped, never fatal.
    optional = {}
    for field in ("support_levels", "resistance_levels",
                  "buy_side_liquidity", "sell_side_liquidity",
                  "demand_zones", "supply_zones"):
        levels, dropped_n = _level_list(
            plan.get(field), field, strict=False, cutoff_day=cutoff_day)
        optional[field] = levels
        if dropped_n:
            dropped[field] = dropped_n

    # Least favorable supported entry: top of entry zone, or top of the
    # add-on zone when present (full add-on fill assumption).
    worst_entry = add_on["high"] if add_on is not None else entry["high"]
    reference_entry = entry["high"]
    risk = worst_entry - stop
    if risk <= 0:
        return {**base, "reasons": ["stop_not_below_worst_entry"]}
    try:
        gross_rr = [(t["price"] - worst_entry) / risk for t in targets]
        first_rr = gross_rr[0]
        minimum_rr_met = _meets_minimum_gross_rr(
            targets[0]["price"], worst_entry, stop)
    except (ArithmeticError, InvalidOperation, OverflowError):
        return {**base, "reasons": ["price_arithmetic_overflow"]}
    if not minimum_rr_met:
        return {**base, "status": "insufficient_reward_risk",
                "reasons": [f"first_target_gross_rr_{first_rr:.2f}"
                            f"_at_worst_entry_below_2"]}

    # Cost model — supplied-but-invalid parameters fail the plan closed.
    costs = _cost_fractions(cost_model)
    if isinstance(costs, str):
        if costs == "unavailable":
            net_rr = None
            cost_status = "unavailable"
        else:
            return {**base, "reasons": [costs]}
    else:
        buy_frac, sell_frac = costs
        entry_cost = worst_entry * (1 + buy_frac)
        stop_net = stop * (1 - sell_frac)
        net_risk = entry_cost - stop_net
        if net_risk <= 0:
            return {**base, "reasons": ["costs_exceed_risk_budget"]}
        try:
            net_rr = ((targets[0]["price"] * (1 - sell_frac)
                       - entry_cost) / net_risk)
        except (ArithmeticError, InvalidOperation, OverflowError):
            return {**base, "reasons": ["cost_adjusted_arithmetic_overflow"]}
        if not net_rr.is_finite():
            return {**base, "reasons": ["cost_adjusted_arithmetic_overflow"]}
        cost_status = "applied"

    # Position sizing — capital, risk budget, concentration, cumulative
    # add-on exposure and liquidity caps. Unsupported inputs never yield
    # an actionable quantity.
    sizing_out = {"status": "unavailable", "actionable": False}
    if sizing is not None:
        try:
            if not isinstance(sizing, dict):
                raise ValueError("sizing_must_be_object")
            equity = _decimal(sizing.get("equity"), "sizing_equity",
                              positive=True)
            risk_pct = _percent_cap(
                sizing.get("risk_pct"), "sizing_risk_pct") / 100
            requested_pos_cap = (
                _percent_cap(sizing.get("max_position_pct"), "max_position_pct")
                if sizing.get("max_position_pct") is not None
                else max_position_pct
            )
            requested_exp_cap = (
                _percent_cap(sizing.get("max_total_exposure_pct"),
                             "max_total_exposure_pct")
                if sizing.get("max_total_exposure_pct") is not None
                else max_exposure_pct
            )
            # Request-level sizing cannot loosen the outer caller/server caps.
            pos_cap = min(max_position_pct, requested_pos_cap) / 100
            exp_cap = min(max_total_exposure_pct_of_equity, requested_exp_cap) / 100
            risk_budget = equity * risk_pct
            risk_per_unit = (worst_entry * (1 + (buy_frac if cost_status ==
                                                 "applied" else 0))
                             - stop * (1 - (sell_frac if cost_status ==
                                            "applied" else 0)))
            if risk_per_unit <= 0:
                raise ValueError("nonpositive_risk_per_unit")
            qty = _floor_ratio(risk_budget, risk_per_unit)
            # Per-position concentration cap on worst-case notional.
            pos_notional_cap = equity * pos_cap / worst_entry
            qty = min(qty, _floor_ratio(equity * pos_cap, worst_entry))
            addon_qty = 0
            addon_risk = Decimal(0)
            if add_on is not None:
                addon_entry = add_on["high"]
                addon_entry_cost = addon_entry * (
                    1 + (buy_frac if cost_status == "applied" else 0))
                addon_stop_net = stop * (
                    1 - (sell_frac if cost_status == "applied" else 0))
                addon_risk_per_unit = addon_entry_cost - addon_stop_net
                if addon_risk_per_unit <= 0:
                    raise ValueError("nonpositive_addon_risk_per_unit")
                remaining_risk_budget = max(
                    Decimal(0), risk_budget - qty * risk_per_unit)
                requested_addon_budget = (
                    equity * _percent_cap(
                        sizing.get("addon_risk_pct"), "addon_risk_pct") / 100
                    if sizing.get("addon_risk_pct") is not None
                    else remaining_risk_budget
                )
                # Explicit add-on budgets are subordinate to the whole-plan
                # risk budget; they can never increase total stop risk.
                addon_budget = min(requested_addon_budget,
                                   remaining_risk_budget)
                addon_qty = max(0, min(
                    qty, _floor_ratio(addon_budget, addon_risk_per_unit)))
                addon_risk = Decimal(addon_qty) * addon_risk_per_unit
            total_qty = qty + addon_qty
            # Apply both combined exposure and concentration caps before
            # allocating the final base/add-on legs.
            exp_cap_qty = _floor_ratio(equity * exp_cap, worst_entry)
            position_cap_qty = _floor_ratio(equity * pos_cap, worst_entry)
            total_qty = min(total_qty, exp_cap_qty, position_cap_qty)
            capped_by = []
            if total_qty < qty + addon_qty:
                capped_by.append("position_or_exposure")
            # A configured liquidity cap without turnover cannot be applied;
            # withhold sizing instead of silently ignoring the constraint.
            if liquidity_cap_pct is not None:
                if plan.get("median_turnover") is None:
                    raise ValueError("median_turnover_required_for_liquidity_cap")
                turnover = _decimal(plan.get("median_turnover"),
                                    "median_turnover", positive=True)
                liq_qty = _floor_ratio(
                    turnover * liquidity_cap_pct / 100, worst_entry)
                if total_qty > liq_qty:
                    total_qty = liq_qty
                    capped_by.append("liquidity_participation")
            # Allocate base first, then the add-on from the remaining cap.
            base_qty = min(qty, total_qty)
            final_addon_qty = min(addon_qty, max(0, total_qty - base_qty))
            if final_addon_qty != addon_qty:
                capped_by.append("add_on_allocation")
            addon_qty = final_addon_qty
            if add_on is not None:
                addon_risk = Decimal(addon_qty) * addon_risk_per_unit
            total_notional = Decimal(total_qty) * worst_entry
            total_risk = Decimal(base_qty) * risk_per_unit + addon_risk
            sizing_out = {
                "status": "computed",
                "actionable": False,
                "base_quantity": str(base_qty),
                "addon_quantity": str(addon_qty) if add_on else "0",
                "total_quantity": str(total_qty),
                "equity": str(equity),
                "risk_budget": str(risk_budget),
                "risk_pct": str(risk_pct * 100),
                "total_risk_amount": str(total_risk),
                "total_notional_at_worst_entry": str(total_notional),
                "concentration_cap_pct": str(pos_cap * 100),
                "exposure_cap_pct": str(exp_cap * 100),
                "capped_by": capped_by,
                "note": "Descriptive sizing only; not an order, fill or "
                        "production recommendation.",
            }
        except (ValueError, KeyError, TypeError, ArithmeticError):
            sizing_out = {"status": "unavailable", "actionable": False,
                          "reason": "sizing_inputs_invalid_or_unsupported"}

    try:
        mid = (entry["low"] + entry["high"]) / 2
        if not mid.is_finite():
            raise ArithmeticError("nonfinite_midpoint")
    except (ArithmeticError, InvalidOperation, OverflowError):
        return {**base, "reasons": ["entry_midpoint_arithmetic_overflow"]}
    labels = ["T1", "T2", "T3"]
    objectives = []
    for i, (t, rr) in enumerate(zip(targets, gross_rr)):
        obj = {"label": labels[i], "price": str(t["price"]),
               "reward_risk_at_worst_entry": str(rr)}
        for key in ("kind", "rationale", "evidence_date", "source_id"):
            if t.get(key) is not None:
                obj[key] = t[key]
        objectives.append(obj)

    plan_out = {
        "entry_zone": {"low": str(entry["low"]), "high": str(entry["high"])},
        "entry_reference_price": str(reference_entry),
        "worst_case_entry_price": str(worst_entry),
        "entry_mid": str(mid),
        "add_on_zone": ({"low": str(add_on["low"]),
                         "high": str(add_on["high"])} if add_on else None),
        "exit_zone": ({"low": str(exit_zone["low"]),
                       "high": str(exit_zone["high"])} if exit_zone else None),
        "structural_stop": str(stop),
        "invalidation_conditions": list(invalidation),
        "objectives": objectives,
        "support_levels": [x["price"] for x in optional["support_levels"]],
        "resistance_levels": [x["price"] for x in optional["resistance_levels"]],
        "buy_side_liquidity": [x["price"] for x in
                               optional["buy_side_liquidity"]],
        "sell_side_liquidity": [x["price"] for x in
                                optional["sell_side_liquidity"]],
        "demand_zones": optional["demand_zones"] or None,
        "supply_zones": optional["supply_zones"] or None,
        "gross_reward_risk_first_target_at_worst_entry":
            str(first_rr),
        "cost_adjusted_reward_risk_first_target":
            (str(net_rr) if net_rr is not None else None),
        "cost_model_status": cost_status,
        "position_sizing": sizing_out,
        "risk_pct_of_equity": (sizing_out.get("risk_pct")
                               if sizing_out.get("status") == "computed"
                               else None),
        "rationale": plan.get("rationale") or plan.get("thesis"),
        "level_status": evidence["level_status"],
        "evidence_attribution_status": "unverified_geometry_only",
        "evidence_dates": sorted({day.isoformat() for day in validated_evidence_dates}),
    }
    if dropped:
        plan_out["dropped_malformed_optional_levels"] = dropped
    return {
        **base,
        "status": "plan_ready",
        "reasons": ["geometry_valid", "evidence_levels_unverified",
                    "minimum_gross_reward_risk_met_at_worst_entry"],
        "plan": plan_out,
        "limitations": [
            "Research geometry only; not an order, fill or recommendation",
            "Reward/risk is computed at the least favorable supported "
            "entry (top of entry or add-on zone)",
            "Levels are inferred chart levels, not verified order-book data",
            "Position sizing is descriptive and capped; no execution or "
            "settlement verification is implied",
        ],
    }

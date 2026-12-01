"""Consolidated horizon-level risk gates for research signals.

Every gate consumes caller-supplied, point-in-time evidence items. A gate
that cannot be verified is ``unavailable`` and blocks eligibility —
missing evidence is never treated as a pass. Gates produce hard blocks and
warnings only; they never create signals, orders or probabilities.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

HORIZONS = ("t_plus_2", "swing", "positional", "investment")

_REGIME_OK = {"bull", "accumulation", "markup"}
_REGIME_BLOCK = {"distribution", "markdown", "correction"}
_CA_OK = {"clear", "adjusted_verified"}


def _decimal(value, field, *, positive=False, signed=False):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"invalid_{field}") from None
    if not number.is_finite() or (positive and number <= 0) \
            or (not signed and not positive and number < 0):
        raise ValueError(f"invalid_{field}")
    return number


def _verified(item: Any, name: str) -> tuple[bool, str | None]:
    """Evidence item contract: dict with status='verified' (or 'observed'
    for descriptive inputs), a nonblank reason-free payload marker and an
    optional ``value``. Returns (ok, failure_reason)."""
    if not isinstance(item, dict):
        return False, f"{name}_evidence_missing"
    if item.get("status") not in {"verified", "observed"}:
        return False, f"{name}_not_verified"
    return True, None


def _gate(status: str, detail: str, **extra) -> dict:
    return {"status": status, "detail": detail, **extra}


def evaluate_risk_gates(evidence: dict, *, horizon: str,
                        minimum_reward_risk: Decimal = Decimal("2.0"),
                        max_position_concentration_pct: Decimal = Decimal("10"),
                        ) -> dict:
    """Evaluate all risk gates for one horizon.

    ``evidence`` keys (each an evidence item or absent):
      market_regime, sector_participation, candidate_classification,
      late_stage_advance, false_breakout, relative_strength,
      reward_risk, position_concentration_pct, corporate_action_status,
      data_freshness, chronology_status, quarantine_status,
      broker_identity_status, execution_constraints, liquidity.

    Returns ``{horizon, eligible, hard_blocks, warnings, gates}`` where
    ``eligible`` is True only when no gate blocks or is unavailable.
    """
    if horizon not in HORIZONS:
        raise ValueError("unsupported_horizon")
    if not isinstance(evidence, dict):
        raise ValueError("evidence_must_be_object")
    rr_floor = _decimal(minimum_reward_risk, "minimum_reward_risk",
                        positive=True)
    if rr_floor < 2:
        raise ValueError("minimum_reward_risk_must_be_at_least_two")
    conc_cap = _decimal(max_position_concentration_pct,
                        "max_position_concentration_pct", positive=True)

    gates: dict[str, dict] = {}

    def need(name):
        ok, reason = _verified(evidence.get(name), name)
        return (evidence.get(name) or {}) if ok else {"_error": reason}

    # --- market regime -------------------------------------------------
    market = need("market_regime")
    if "_error" in market:
        gates["market_regime"] = _gate("unavailable", market["_error"])
    else:
        regime = market.get("value") or market.get("regime")
        if regime in _REGIME_OK:
            gates["market_regime"] = _gate("pass", f"regime_{regime}")
        elif regime in _REGIME_BLOCK:
            gates["market_regime"] = _gate("block", f"regime_{regime}")
        else:
            gates["market_regime"] = _gate("unavailable",
                                            "regime_unknown_or_unverified")

    # --- sector participation ------------------------------------------
    sector = need("sector_participation")
    if "_error" in sector:
        gates["sector_participation"] = _gate("unavailable", sector["_error"])
    else:
        alignment = sector.get("value") or sector.get("alignment")
        excess = sector.get("excess_return")
        if alignment in {"leading", "improving", "leading_or_improving"}:
            try:
                ok_excess = excess is None or \
                    _decimal(excess, "sector_excess", signed=True) > 0
            except ValueError:
                ok_excess = False
            gates["sector_participation"] = _gate(
                "pass" if ok_excess else "warn",
                "sector_alignment_supportive"
                if ok_excess else "sector_excess_return_not_positive")
        else:
            gates["sector_participation"] = _gate(
                "block", f"sector_alignment_{alignment or 'unknown'}")

    # --- distribution / candidate risk ---------------------------------
    candidate = need("candidate_classification")
    if "_error" in candidate:
        gates["distribution_risk"] = _gate("unavailable",
                                            candidate["_error"])
    else:
        cls = candidate.get("value") or candidate.get("classification")
        gates["distribution_risk"] = _gate(
            "block" if cls == "distribution_risk_candidate" else "pass",
            f"candidate_{cls or 'unclassified'}")

    # --- late-stage advance ---------------------------------------------
    late = need("late_stage_advance")
    if "_error" in late:
        gates["late_stage_advance"] = _gate("unavailable", late["_error"])
    else:
        value = late.get("value", late.get("late_stage"))
        gates["late_stage_advance"] = _gate(
            "warn" if value is True else "pass",
            "late_stage_extension_evidence" if value is True
            else "no_late_stage_evidence")

    # --- false breakout --------------------------------------------------
    fb = need("false_breakout")
    if "_error" in fb:
        gates["false_breakout"] = _gate("unavailable", fb["_error"])
    else:
        failed = fb.get("value", fb.get("failed_breakout"))
        gates["false_breakout"] = _gate(
            "block" if failed is True else "pass",
            "failed_breakout_evidence" if failed is True
            else "no_failed_breakout_evidence")

    # --- relative strength ------------------------------------------------
    rs = need("relative_strength")
    if "_error" in rs:
        gates["relative_strength"] = _gate("unavailable", rs["_error"])
    else:
        try:
            rs_value = _decimal(rs.get("value", rs.get("excess_return")),
                                "relative_strength", signed=True)
            gates["relative_strength"] = _gate(
                "pass" if rs_value > 0 else "block",
                f"relative_strength_{'positive' if rs_value > 0 else 'non_positive'}")
        except ValueError:
            gates["relative_strength"] = _gate("unavailable",
                                                "relative_strength_value_invalid")

    # --- reward/risk ------------------------------------------------------
    rr = need("reward_risk")
    if "_error" in rr:
        gates["reward_risk"] = _gate("unavailable", rr["_error"])
    else:
        try:
            rr_value = _decimal(rr.get("value", rr.get("reward_risk")),
                                "reward_risk", positive=True)
            gates["reward_risk"] = _gate(
                "pass" if rr_value >= rr_floor else "block",
                f"reward_risk_{rr_value}_vs_min_{rr_floor}")
        except ValueError:
            gates["reward_risk"] = _gate("unavailable",
                                          "reward_risk_value_invalid")

    # --- position concentration -------------------------------------------
    conc = need("position_concentration_pct")
    if "_error" in conc:
        gates["position_concentration"] = _gate("unavailable", conc["_error"])
    else:
        try:
            pct = _decimal(conc.get("value"), "position_concentration",
                           positive=True)
            gates["position_concentration"] = _gate(
                "pass" if pct <= conc_cap else "block",
                f"concentration_{pct}pct_vs_cap_{conc_cap}pct")
        except ValueError:
            gates["position_concentration"] = _gate(
                "unavailable", "concentration_value_invalid")

    # --- corporate-action uncertainty --------------------------------------
    ca = need("corporate_action_status")
    if "_error" in ca:
        gates["corporate_action_uncertainty"] = _gate("unavailable",
                                                      ca["_error"])
    else:
        status = ca.get("value") or ca.get("status")
        gates["corporate_action_uncertainty"] = _gate(
            "pass" if status in _CA_OK else "block",
            f"ca_status_{status or 'unknown'}")

    # --- data freshness -----------------------------------------------------
    fresh = need("data_freshness")
    if "_error" in fresh:
        gates["stale_or_invalid_data"] = _gate("unavailable", fresh["_error"])
    else:
        as_of = fresh.get("value") or fresh.get("as_of")
        try:
            day = date.fromisoformat(str(as_of))
            age = (date.today() - day).days
            gates["stale_or_invalid_data"] = _gate(
                "pass" if age <= 10 else ("warn" if age <= 30 else "block"),
                f"data_age_{age}_days")
        except (TypeError, ValueError):
            gates["stale_or_invalid_data"] = _gate("unavailable",
                                                    "freshness_date_invalid")

    # --- chronology -----------------------------------------------------------
    chrono = need("chronology_status")
    if "_error" in chrono:
        gates["unresolved_chronology"] = _gate("unavailable", chrono["_error"])
    else:
        status = chrono.get("value") or chrono.get("status")
        gates["unresolved_chronology"] = _gate(
            "pass" if status in {"verified", "resolved", "chronology_verified"}
            else "block",
            f"chronology_{status or 'unknown'}")

    # --- quarantine -------------------------------------------------------------
    quar = need("quarantine_status")
    if "_error" in quar:
        gates["quarantined_records"] = _gate("unavailable", quar["_error"])
    else:
        status = quar.get("value") or quar.get("status")
        gates["quarantined_records"] = _gate(
            "pass" if status in {"clean", "none", "clear"} else "block",
            f"quarantine_{status or 'unknown'}")

    # --- broker identity ---------------------------------------------------------
    broker_id = need("broker_identity_status")
    if "_error" in broker_id:
        gates["unsupported_broker_identity"] = _gate(
            "unavailable", broker_id["_error"])
    else:
        status = broker_id.get("value") or broker_id.get("status")
        gates["unsupported_broker_identity"] = _gate(
            "pass" if status in {"verified", "not_required", "none_present"}
            else "warn",
            f"broker_identity_{status or 'unknown'}")

    # --- execution / settlement ----------------------------------------------------
    exe = need("execution_constraints")
    if "_error" in exe:
        gates["execution_settlement"] = _gate("unavailable", exe["_error"])
    else:
        status = exe.get("value") or exe.get("status")
        gates["execution_settlement"] = _gate(
            "pass" if status in {"clear", "verified", "permitted"}
            else "block",
            f"execution_{status or 'unknown'}")

    # --- illiquidity -----------------------------------------------------------------
    liq = need("liquidity")
    if "_error" in liq:
        gates["illiquidity"] = _gate("unavailable", liq["_error"])
    else:
        metrics = liq.get("value") if isinstance(liq.get("value"), dict) \
            else liq
        try:
            turnover = _decimal(metrics.get("turnover"),
                                "liquidity_turnover", positive=True)
            spread = _decimal(metrics.get("spread_pct"),
                              "liquidity_spread", positive=True)
            ok = turnover >= Decimal("1000000") and spread <= Decimal("2")
            gates["illiquidity"] = _gate(
                "pass" if ok else "block",
                f"turnover_{turnover}_spread_{spread}")
        except ValueError:
            gates["illiquidity"] = _gate("unavailable",
                                          "liquidity_metrics_invalid")

    # Investment horizon additionally requires fundamental evidence.
    if horizon == "investment":
        fund = need("fundamental_evidence")
        if "_error" in fund:
            gates["fundamental_valuation_evidence"] = _gate(
                "unavailable", fund["_error"])
        else:
            gates["fundamental_valuation_evidence"] = _gate(
                "pass", "fundamental_evidence_present")

    hard_blocks = sorted(name for name, g in gates.items()
                         if g["status"] in {"block", "unavailable"})
    warnings = sorted(name for name, g in gates.items()
                      if g["status"] == "warn")
    return {
        "horizon": horizon,
        "eligible": not hard_blocks,
        "hard_blocks": hard_blocks,
        "warnings": warnings,
        "gates": gates,
        "policy": "fail_closed_unverified_gate_blocks_eligibility",
        "research_only": True,
        "probability": None,
    }

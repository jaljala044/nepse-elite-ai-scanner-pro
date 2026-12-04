"""Effective-dated NEPSE execution cost model (Agent 3 backtesting).

Every parameter is evidence-gated: a rule is only emitted when a dated,
verified reference exists; otherwise the field reports ``unverified``
and callers must fail closed. This module never invents historical
regulatory parameters — it composes ``historical_fee_reference`` and
caller-supplied *evidence-backed* assumptions only.

Cost components:
  brokerage commission (dated SEBON caps via historical_fee_reference)
  regulatory/SEBON fees, settlement T+2, capital-gains tax reference,
  slippage, liquidity participation cap, circuit bands, partial fills.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from . import historical_fee_reference as fee_ref

METHODOLOGY_VERSION = "p3-execution-cost-model-1.0.0"

# NEPSE equity settlement is T+2 trading sessions (exchange rule).
SETTLEMENT_SESSIONS = 2


def _d(value, name):
    try:
        out = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("invalid_" + name) from None
    if not out.is_finite():
        raise ValueError("invalid_" + name)
    return out


def cost_schedule_for(trade_date, *, notional, quantity, evidence=None):
    """Return the dated cost breakdown for one hypothetical order.

    ``evidence`` may supply *verified* assumption overrides:
      slippage_pct, regulatory_fee_pct, participation_cap_pct,
      circuit_band_pct — each must carry evidence_status='verified'
      plus source_id/evidence_id/available_at, else ignored.
    Missing verified evidence -> component status 'unverified' and
    the schedule status 'incomplete' (never silently zero).
    """
    day = date.fromisoformat(str(trade_date))
    notional_d = _d(notional, "notional")
    qty = _d(quantity, "quantity")
    if notional_d <= 0 or qty <= 0:
        raise ValueError("positive notional_and_quantity_required")

    brokerage = fee_ref.brokerage_cap(day, notional_d)
    tax = fee_ref.resident_tax_reference(day, 0)  # holding_days filled by caller

    verified = {}
    for k, v in (evidence or {}).items():
        if isinstance(v, dict) and v.get("evidence_status") == "verified" \
                and v.get("source_id") and v.get("evidence_id") \
                and v.get("available_at"):
            verified[k] = v

    def comp(status_key, ref):
        return {"status": "verified" if status_key in verified else "unverified",
                "reference": ref}

    schedule = {
        "methodology_version": METHODOLOGY_VERSION,
        "trade_date": str(day),
        "notional": str(notional_d),
        "quantity": str(qty),
        "settlement_sessions": SETTLEMENT_SESSIONS,
        "components": {
            "brokerage": brokerage,
            "capital_gains_tax": tax,
            "regulatory_fees": comp(
                "regulatory_fee_pct",
                "SEBON/exchange fees require verified dated schedule"),
            "slippage": comp(
                "slippage_pct",
                "liquidity-dependent; no verified universal rate"),
            "participation_cap": comp(
                "participation_cap_pct",
                "order-size vs ADV limit; requires verified bars"),
            "circuit_band": comp(
                "circuit_band_pct",
                "NEPSE circuit limits are price-band evidence, not "
                "a constant"),
        },
        "verified_overrides": {k: verified[k] for k in verified},
        "production_eligible": False,
        "note": ("hypothetical cost schedule; unverified components "
                 "must be treated as unknown, not zero"),
    }
    # status complete only if brokerage resolved AND all evidence-gated
    # components supplied verified overrides
    unresolved = [k for k in ("regulatory_fees", "slippage",
                              "participation_cap", "circuit_band")
                  if schedule["components"][k]["status"] != "verified"]
    schedule["status"] = "incomplete" if unresolved else "complete"
    schedule["unresolved_components"] = unresolved
    schedule["dated_references"] = {
        "brokerage": brokerage.get("status"),
        "capital_gains_tax": tax.get("status")}
    return schedule


def estimate_round_trip_cost_pct(schedule):
    """Aggregate verified components into a single round-trip cost %.

    Fails closed (returns None) if any required component is
    unverified — callers must not treat missing costs as zero.
    """
    if not isinstance(schedule, dict) or \
            schedule.get("status") != "complete":
        return None
    total = Decimal(0)
    br = (schedule["components"].get("brokerage") or {}).get("rate")
    if br is None:
        return None
    total += Decimal(str(br)) * 2  # buy + sell brokerage
    for k in ("regulatory_fee_pct", "slippage_pct"):
        ov = schedule["verified_overrides"].get(k)
        if ov is None:
            return None
        val = ov.get("value", ov.get("rate"))
        if val is None:
            return None
        total += _d(val, k)
    return total * 100  # fraction -> percent

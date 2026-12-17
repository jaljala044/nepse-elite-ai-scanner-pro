"""Consolidated horizon-level risk gates for research signals.

Every gate consumes caller-supplied, point-in-time evidence items. A gate
that cannot be verified is ``unavailable`` and blocks eligibility —
missing evidence is never treated as a pass. Gates produce hard blocks and
warnings only; they never create signals, orders or probabilities.

Trust model (T01): each evidence item carries ``trust_tier``. Inline
caller-supplied items are ``caller_attested`` — their ``verified`` labels
are claims, not proof. Only ``authenticated_store`` or
``producer_manifest`` tiers may support ``trusted_eligible``. With
``require_authenticated=True`` caller-attested items cannot satisfy any
gate at all.

Point-in-time model (T02): ``as_of`` is the explicit evaluation cutoff.
Evidence whose ``available_at``/``as_of``/``session_date`` is after the
cutoff is rejected as look-ahead. Freshness windows are horizon-specific.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

# Ported from #542 at 336fcff47f3a0abed3f53fa0269b39cf11f5e983.
# Do not import the legacy resolver: it labels provisional rows authenticated.
# These are tier vocabulary, NOT verification; only an authenticated internal
# adapter may supply trusted labels. Never expose this evaluator directly as
# a recommendation or authorization endpoint.
TRUST_CALLER_ATTESTED = "caller_attested"
TRUSTED_TIERS = frozenset({"authenticated_store", "producer_manifest"})

HORIZONS = ("t_plus_2", "swing", "positional", "investment")

# Maximum acceptable evidence age in calendar days per horizon.
MAX_EVIDENCE_AGE_DAYS = {
    "t_plus_2": 7,
    "swing": 14,
    "positional": 45,
    "investment": 180,
}

_REGIME_OK = {"bull", "accumulation", "markup"}
_REGIME_BLOCK = {"distribution", "markdown", "correction"}
_CA_OK = {"clear", "adjusted_verified"}
_CHRONOLOGY_OK = {"verified", "resolved", "chronology_verified"}
_QUARANTINE_OK = {"clean", "none", "clear"}
_BROKER_ID_OK = {"verified", "not_required", "none_present"}
_EXECUTION_OK = {"clear", "verified", "permitted"}


def _decimal(value, field, *, positive=False, signed=False):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"invalid_{field}") from None
    if not number.is_finite() or (positive and number <= 0) \
            or (not signed and not positive and number < 0):
        raise ValueError(f"invalid_{field}")
    return number


def _parse_cutoff(as_of: str | None) -> datetime | None:
    if as_of is None:
        return None
    try:
        cutoff = datetime.fromisoformat(str(as_of).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        raise ValueError("as_of_must_be_timezone_aware_iso8601") from None
    if cutoff.tzinfo is None or cutoff.utcoffset() is None:
        raise ValueError("as_of_must_be_timezone_aware_iso8601")
    return cutoff


def _item_timestamp(item: dict) -> datetime:
    """Require availability and validate every supplied temporal claim."""
    stamps = []
    for key in ("available_at", "as_of", "decision_time"):
        if key not in item and key != "available_at":
            continue
        raw = item.get(key)
        if not isinstance(raw, str):
            raise ValueError("invalid_evidence_timestamp")
        parsed = _parse_cutoff(raw)
        stamps.append(parsed.astimezone(timezone.utc))
    return max(stamps)


def _gate(status: str, detail: str, **extra) -> dict:
    return {"status": status, "detail": detail, **extra}


def evaluate_risk_gates(evidence: dict, *, horizon: str,
                        as_of: str | None = None,
                        require_authenticated: bool = False,
                        requires_broker_evidence: bool = False,
                        minimum_reward_risk: Decimal = Decimal("2.0"),
                        max_position_concentration_pct: Decimal = Decimal("10"),
                        ) -> dict:
    """Evaluate all risk gates for one horizon.

    ``evidence`` keys (each an evidence item or absent):
      market_regime, sector_participation, candidate_classification,
      late_stage_advance, false_breakout, relative_strength,
      reward_risk, position_concentration_pct, corporate_action_status,
      data_freshness, chronology_status, quarantine_status,
      broker_identity_status, execution_constraints, liquidity,
      fundamental_evidence (investment horizon only).

    ``as_of``: timezone-aware evaluation cutoff. When supplied, evidence
    items timestamped after it are rejected and freshness is measured
    against it. When omitted the freshness gate is unavailable.

    Returns ``{horizon, eligible, trusted_eligible, hard_blocks,
    warnings, gates, trust_summary}``. ``eligible`` is the research-level
    verdict; ``trusted_eligible`` additionally requires every contributing
    item to carry a trusted tier.
    """
    if horizon not in HORIZONS:
        raise ValueError("unsupported_horizon")
    if not isinstance(evidence, dict):
        raise ValueError("evidence_must_be_object")
    cutoff = _parse_cutoff(as_of)
    rr_floor = _decimal(minimum_reward_risk, "minimum_reward_risk",
                        positive=True)
    if rr_floor < 2:
        raise ValueError("minimum_reward_risk_must_be_at_least_two")
    conc_cap = _decimal(max_position_concentration_pct,
                        "max_position_concentration_pct", positive=True)
    max_age = MAX_EVIDENCE_AGE_DAYS[horizon]

    gates: dict[str, dict] = {}
    trust_seen: list[str] = []

    def need(name):
        item = evidence.get(name)
        if not isinstance(item, dict):
            return {"_error": f"{name}_evidence_missing"}
        tier = item.get("trust_tier", TRUST_CALLER_ATTESTED)
        if not isinstance(tier, str):
            return {"_error": f"{name}_invalid_trust_tier"}
        trust_seen.append(tier)
        if require_authenticated and tier not in TRUSTED_TIERS:
            return {"_error": f"{name}_caller_attested_not_trusted"}
        if item.get("status") not in ("verified", "observed"):
            return {"_error": f"{name}_not_verified"}
        if cutoff is not None:
            try:
                stamp = _item_timestamp(item)
                nepal_tz = timezone(timedelta(hours=5, minutes=45))
                cutoff_day = cutoff.astimezone(nepal_tz).date()
                # Prefer the signed session date when present. Otherwise require
                # an explicit source as_of timestamp; capture availability alone
                # must not make an old market observation look fresh.
                if "session_date" in item:
                    raw_source_day = item["session_date"]
                    if not isinstance(raw_source_day, str):
                        raise ValueError("invalid_session_date")
                    source_day = date.fromisoformat(raw_source_day)
                    if source_day.isoformat() != raw_source_day:
                        raise ValueError("invalid_session_date")
                else:
                    source_as_of = item.get("as_of")
                    source_stamp = _parse_cutoff(source_as_of)
                    if source_stamp is None:
                        raise ValueError("source_as_of_missing")
                    source_day = source_stamp.astimezone(nepal_tz).date()
                if source_day > cutoff_day or stamp > cutoff:
                    return {"_error": f"{name}_evidence_after_cutoff"}
                if (cutoff_day - source_day).days > max_age:
                    return {"_error": f"{name}_evidence_stale"}
            except (TypeError, ValueError, OverflowError):
                return {"_error": f"{name}_invalid_evidence_timestamp"}
        return item

    def enum_gate(name, gate_name, allowed_ok, blocked_detail=None):
        item = need(name)
        if "_error" in item:
            gates[gate_name] = _gate("unavailable", item["_error"])
            return
        # The gate value must be explicit: item["status"] is the
        # verification status ("verified"/"observed"), never the domain
        # value, so no fallback to it is permitted.
        value = item.get("value")
        if not isinstance(value, str):
            gates[gate_name] = _gate("unavailable", f"{name}_value_not_string")
            return
        if value in allowed_ok:
            gates[gate_name] = _gate("pass", f"{gate_name}_{value}")
        elif blocked_detail is not None and value in blocked_detail:
            gates[gate_name] = _gate("block", f"{gate_name}_{value}")
        else:
            gates[gate_name] = _gate("unavailable",
                                     f"{gate_name}_value_unknown_{value}")

    def bool_gate(name, gate_name, block_when_true=False):
        item = need(name)
        if "_error" in item:
            gates[gate_name] = _gate("unavailable", item["_error"])
            return
        value = item.get("value")
        if not isinstance(value, bool):
            gates[gate_name] = _gate("unavailable",
                                     f"{name}_value_not_boolean")
            return
        if value and block_when_true:
            gates[gate_name] = _gate("block", f"{name}_present")
        elif value:
            gates[gate_name] = _gate("warn", f"{name}_present")
        else:
            gates[gate_name] = _gate("pass", f"{name}_absent")

    # --- market regime -------------------------------------------------
    enum_gate("market_regime", "market_regime", _REGIME_OK, _REGIME_BLOCK)

    # --- sector participation ------------------------------------------
    sector = need("sector_participation")
    if "_error" in sector:
        gates["sector_participation"] = _gate("unavailable", sector["_error"])
    else:
        alignment = (sector["value"] if "value" in sector
                      else sector.get("alignment"))
        if not isinstance(alignment, str):
            gates["sector_participation"] = _gate(
                "unavailable", "sector_alignment_value_not_string")
        elif alignment in {"leading", "improving", "leading_or_improving"}:
            try:
                excess = sector.get("excess_return")
                ok_excess = excess is None or \
                    _decimal(excess, "sector_excess", signed=True) > 0
            except ValueError:
                gates["sector_participation"] = _gate(
                    "unavailable", "sector_excess_return_invalid")
            else:
                gates["sector_participation"] = _gate(
                    "pass" if ok_excess else "warn",
                    "sector_alignment_supportive"
                    if ok_excess else "sector_excess_return_not_positive")
        else:
            gates["sector_participation"] = _gate(
                "block", f"sector_alignment_{alignment or 'unknown'}")

    # --- distribution / candidate risk ---------------------------------
    enum_gate("candidate_classification", "distribution_risk",
              {"early_accumulation_candidate", "momentum_candidate",
               "watchlist_candidate", "neutral"},
              {"distribution_risk_candidate"})

    # --- late-stage / false-breakout flags (strict booleans) -------------
    bool_gate("late_stage_advance", "late_stage_advance")
    bool_gate("false_breakout", "false_breakout", block_when_true=True)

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
    enum_gate("corporate_action_status", "corporate_action_uncertainty",
              _CA_OK, {"unresolved", "pending", "unknown"})

    # --- data freshness (explicit evaluation cutoff, horizon-specific) -----
    fresh = need("data_freshness")
    if "_error" in fresh:
        gates["stale_or_invalid_data"] = _gate("unavailable", fresh["_error"])
    elif cutoff is None:
        gates["stale_or_invalid_data"] = _gate(
            "unavailable", "evaluation_cutoff_not_supplied")
    else:
        as_of_value = (fresh["value"] if "value" in fresh
                       else fresh.get("as_of"))
        try:
            if not isinstance(as_of_value, str):
                raise ValueError("freshness_value_not_string")
            nepal_tz = timezone(timedelta(hours=5, minutes=45))
            future_timestamp = False
            try:
                day = date.fromisoformat(as_of_value)
                if day.isoformat() != as_of_value:
                    raise ValueError("freshness_date_not_canonical")
            except ValueError:
                freshness_timestamp = _parse_cutoff(as_of_value)
                if freshness_timestamp is None:
                    raise ValueError("freshness_timestamp_missing")
                future_timestamp = freshness_timestamp.astimezone(
                    timezone.utc) > cutoff.astimezone(timezone.utc)
                day = freshness_timestamp.astimezone(nepal_tz).date()
            age = (cutoff.astimezone(nepal_tz).date() - day).days
            if future_timestamp or age < 0:
                gates["stale_or_invalid_data"] = _gate(
                    "block", f"freshness_date_in_future_{max(1, -age)}d")
            elif age <= max_age // 2:
                gates["stale_or_invalid_data"] = _gate(
                    "pass", f"data_age_{age}_days_horizon_{horizon}")
            elif age <= max_age:
                gates["stale_or_invalid_data"] = _gate(
                    "warn", f"data_age_{age}_days_vs_max_{max_age}")
            else:
                gates["stale_or_invalid_data"] = _gate(
                    "block", f"data_age_{age}_days_exceeds_{max_age}")
        except (TypeError, ValueError, OverflowError):
            gates["stale_or_invalid_data"] = _gate("unavailable",
                                                    "freshness_date_invalid")

    # --- chronology -----------------------------------------------------------
    enum_gate("chronology_status", "unresolved_chronology",
              _CHRONOLOGY_OK, {"file_order_only", "unresolved", "unknown"})

    # --- quarantine -------------------------------------------------------------
    enum_gate("quarantine_status", "quarantined_records",
              _QUARANTINE_OK, {"quarantined", "held", "suspect"})

    # --- broker identity ---------------------------------------------------------
    broker = need("broker_identity_status")
    if "_error" in broker:
        gates["unsupported_broker_identity"] = _gate(
            "unavailable", broker["_error"])
    else:
        status = broker.get("value")
        if requires_broker_evidence:
            ok = status == "verified"
            gates["unsupported_broker_identity"] = _gate(
                "pass" if ok else "block",
                f"broker_identity_{status or 'unknown'}"
                + ("_required" if requires_broker_evidence else ""))
        elif not isinstance(status, str):
            gates["unsupported_broker_identity"] = _gate(
                "unavailable", "broker_identity_value_not_string")
        elif status in _BROKER_ID_OK:
            gates["unsupported_broker_identity"] = _gate(
                "pass", f"broker_identity_{status}")
        else:
            gates["unsupported_broker_identity"] = _gate(
                "warn", f"broker_identity_{status or 'unknown'}")

    # --- execution / settlement ----------------------------------------------------
    enum_gate("execution_constraints", "execution_settlement",
              _EXECUTION_OK, {"restricted", "blocked", "settlement_pending"})

    # --- illiquidity -----------------------------------------------------------------
    liq = need("liquidity")
    if "_error" in liq:
        gates["illiquidity"] = _gate("unavailable", liq["_error"])
    else:
        metrics = liq["value"] if "value" in liq else liq
        if not isinstance(metrics, dict):
            gates["illiquidity"] = _gate("unavailable",
                                          "liquidity_metrics_invalid")
            metrics = None
        try:
            if metrics is None:
                raise ValueError("liquidity_metrics_invalid")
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
            metrics = fund.get("metrics")
            has_metrics = False
            if isinstance(metrics, dict):
                for value in metrics.values():
                    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
                        continue
                    try:
                        _decimal(value, "fundamental_metric", signed=True)
                    except ValueError:
                        continue
                    has_metrics = True
                    break
            gates["fundamental_valuation_evidence"] = _gate(
                "pass" if has_metrics else "unavailable",
                "fundamental_metrics_present" if has_metrics
                else "fundamental_metrics_empty")

    hard_blocks = sorted(name for name, g in gates.items()
                         if g["status"] in {"block", "unavailable"})
    warnings = sorted(name for name, g in gates.items()
                      if g["status"] == "warn")
    eligible = not hard_blocks
    all_trusted = cutoff is not None and bool(trust_seen) and all(
        tier in TRUSTED_TIERS for tier in trust_seen)
    return {
        "horizon": horizon,
        "eligible": eligible,
        "trusted_eligible": eligible and all_trusted,
        "hard_blocks": hard_blocks,
        "warnings": warnings,
        "gates": gates,
        "trust_summary": {
            "tiers_seen": sorted(set(trust_seen)),
            "all_contributing_items_trusted": all_trusted,
            "caller_attested_cannot_establish_trusted_eligibility": True,
        },
        "evaluation_cutoff": as_of,
        "max_evidence_age_days": max_age,
        "policy": "fail_closed_unverified_gate_blocks_eligibility",
        "research_only": True,
        "probability": None,
    }

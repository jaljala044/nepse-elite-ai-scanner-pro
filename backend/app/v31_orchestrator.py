"""End-to-end V3.1 horizon scanner orchestration (T08).

Single point-in-time evaluation contract connecting the eight-component
scoring engine, horizon risk gates, trade-plan builder, investment
review and market-health context into independent per-horizon outputs.

Every symbol×horizon result is evaluated independently — a recommendation
is never copied across horizons. All outputs are research-only; all recommendation outputs are frozen to NO_TRADE. Caller mappings cannot
satisfy authenticated risk prerequisites. Missing evidence withholds scores rather than imputing.
"""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
from typing import Any

from .risk_gates import evaluate_risk_gates
from .scoring_engine import score_feature_bundle
from .trade_plan import build_trade_plan
from .investment_horizon import generate_investment_review
from .research_trust import stamp_mapping
from .fundamental_evidence import _aware

HORIZONS = ("t_plus_2", "swing", "positional", "investment")
TECHNICAL_HORIZONS = ("t_plus_2", "swing", "positional")


def _strict_bool(value: Any) -> bool:
    """Only a real boolean True counts; strings/ints never convert."""
    return value is True


def _horizon_candidate(candidate: dict, horizon: str) -> dict:
    """Merge horizon-specific inputs over the base candidate.

    ``candidate["horizon_inputs"][horizon]`` may override any candidate
    field (feature_bundle, risk_evidence, trade_plan, cost_model,
    sizing, stage1_quality, structure_confirmed, liquidity_ok,
    market_tradeable, broker_dependent, require_authenticated,
    fundamentals, valuation). Horizons are never evaluated on
    accidentally identical inputs.
    """
    horizon_inputs = candidate.get("horizon_inputs")
    overrides = {}
    if isinstance(horizon_inputs, dict):
        specific = horizon_inputs.get(horizon)
        if isinstance(specific, dict):
            overrides = specific
    merged = {k: v for k, v in candidate.items() if k != "horizon_inputs"}
    merged.update({k: v for k, v in overrides.items() if k != "symbol"})
    return merged


_SECTOR_ALIGNMENT = {
    "Leading": "leading",
    "Improving": "improving",
    "Neutral": "neutral",
    "Weakening": "weakening",
    "Lagging": "lagging",
}


def _sector_participation_evidence(candidate: dict,
                                   sector_rotation: dict | None) -> dict | None:
    """Derive a sector_participation risk item from validated rotation.

    Only an ``observed`` rotation snapshot contributes; insufficient or
    malformed context returns None so the gate stays unavailable rather
    than being imputed. The derived item is caller-attested context —
    it can satisfy the research gate but never the trusted tier.
    """
    if not isinstance(sector_rotation, dict):
        return None
    if sector_rotation.get("status") != "observed":
        return None
    sectors = sector_rotation.get("sectors")
    sector_name = candidate.get("sector")
    if not isinstance(sectors, dict) or not isinstance(sector_name, str):
        return None
    item = sectors.get(sector_name)
    if not isinstance(item, dict):
        return None
    classification = item.get("classification")
    if not isinstance(classification, str) or classification not in _SECTOR_ALIGNMENT:
        return None
    return {
        "status": "observed",
        "value": _SECTOR_ALIGNMENT[classification],
        "excess_return": item.get("weighted_excess_return_pct"),
        "trust_tier": "caller_attested",
        "source": "sector_rotation_context",
        "as_of": sector_rotation.get("as_of_session") or
                sector_rotation.get("decision_time"),
    }


def evaluate_candidate(candidate: dict, *, horizon: str,
                       decision_time: str,
                       market_regime: str | None = None,
                       sector_evidence: dict | None = None) -> dict:
    """Evaluate one candidate for one horizon under a single PIT cutoff.

    ``candidate`` keys: ``feature_bundle``, ``stage1_quality``,
    ``structure_confirmed``, ``liquidity_ok``, ``market_tradeable``,
    ``risk_evidence`` (gate mapping), optional ``horizon_inputs``
    (per-horizon overrides), ``trade_plan`` + ``cost_model`` + ``sizing``
    (technical horizons), ``fundamentals`` + ``valuation`` (investment),
    ``broker_dependent`` flag. ``market_regime`` optionally supplies
    validated market context for a missing market_regime gate.
    """
    if horizon not in HORIZONS:
        raise ValueError("unsupported_horizon")
    if not isinstance(candidate, dict):
        raise ValueError("candidate_must_be_object")
    cutoff = _aware(decision_time)
    if cutoff is None:
        raise ValueError("decision_time_must_be_timezone_aware")
    if cutoff > datetime.now(timezone.utc):
        raise ValueError("future_decision_time")
    candidate = _horizon_candidate(candidate, horizon)
    if market_regime and isinstance(candidate.get("risk_evidence"), dict) \
            and "market_regime" not in candidate["risk_evidence"]:
        candidate = dict(candidate)
        candidate["risk_evidence"] = dict(candidate["risk_evidence"])
        candidate["risk_evidence"]["market_regime"] = {
            "status": "observed", "value": market_regime,
            "trust_tier": "caller_attested",
            "source": "market_health_context"}
    existing = candidate.get("risk_evidence")
    if sector_evidence is not None and (
            not isinstance(existing, dict)
            or "sector_participation" not in existing):
        candidate = dict(candidate)
        candidate["risk_evidence"] = dict(existing) if isinstance(existing, dict) else {}
        candidate["risk_evidence"]["sector_participation"] = sector_evidence

    bundle = candidate.get("feature_bundle") or {}
    risk_evidence = stamp_mapping(candidate.get("risk_evidence") or {})
    gates = evaluate_risk_gates(
        risk_evidence, horizon=horizon, as_of=decision_time,
        require_authenticated=True,
        requires_broker_evidence=True)

    result = {
        "horizon": horizon,
        "symbol": candidate.get("symbol"),
        "risk_gates": gates,
        "score": None,
        "trade_plan": None,
        "investment_review": None,
        "horizon_action": "NO_TRADE",
        "status": "withheld",
        "reasons": [],
        "research_only": True,
        "production_eligible": False,
        "buy_authorized": False,
        "probability": None,
    }

    if not gates["eligible"] or not gates["trusted_eligible"]:
        result["reasons"] = [f"risk_gate_blocked:{b}"
                             for b in gates["hard_blocks"]]
        result["reasons"].append("server_reviewed_qualification_required")
        result["status"] = "withheld"
        return result

    if horizon == "investment":
        review = generate_investment_review(
            {"symbol": candidate.get("symbol"),
             "fundamentals": candidate.get("fundamentals"),
             "valuation": candidate.get("valuation"),
             "as_of_date": cutoff.astimezone(timezone(timedelta(hours=5, minutes=45))).date().isoformat()},
            as_of_date=cutoff.astimezone(timezone(timedelta(hours=5, minutes=45))).date().isoformat(),
            as_of_timestamp=decision_time)
        result["investment_review"] = review
        if review["status"] != "review_candidate":
            result["reasons"] = review["reasons"]
            return result
        # Investment horizon never produces BUY from fundamentals alone;
        # it produces a research review candidate at most.
        result["horizon_action"] = "NO_TRADE"
        result["status"] = "review_candidate"
        result["reasons"] = review["reasons"]
        return result

    plan_input = candidate.get("trade_plan")
    plan_result = None
    reward_risk = None
    if isinstance(plan_input, dict):
        plan_result = build_trade_plan(
            plan_input, horizon=horizon, eligible=True, as_of=decision_time,
            cost_model=candidate.get("cost_model"),
            sizing=candidate.get("sizing"))
        result["trade_plan"] = plan_result
        if plan_result["status"] == "plan_ready":
            # Net reward/risk governs eligibility whenever a cost model
            # was applied; gross is the fallback only when costs are
            # genuinely unavailable.
            reward_risk = plan_result["plan"][
                "cost_adjusted_reward_risk_first_target"]
            if reward_risk is None:
                reward_risk = plan_result["plan"][
                    "gross_reward_risk_first_target_at_worst_entry"]
            # Negative net R:R means costs consume the edge; the plan
            # preserves the exact value, scoring receives a floored 0.
            try:
                if float(reward_risk) < 0:
                    reward_risk = 0.0
            except (TypeError, ValueError):
                reward_risk = None
    elif gates["gates"].get("reward_risk", {}).get("status") == "pass":
        reward_risk = risk_evidence.get("reward_risk", {}).get("value")

    try:
        score = score_feature_bundle(
            bundle,
            stage1_quality="UNKNOWN",
            structure_confirmed=False,
            liquidity_ok=False,
            market_tradeable=False,
            reward_risk=reward_risk,
            hard_blocks=gates["hard_blocks"],
        )
    except (ValueError, TypeError) as exc:
        result["reasons"] = [f"scoring_input_invalid:{exc}"]
        result["status"] = "withheld"
        return result
    result["score"] = {**score, "action": "NO_TRADE"}
    result["horizon_action"] = "NO_TRADE"
    result["status"] = "scored"
    result["reasons"] = score["buy_blockers"]
    return result


def build_horizon_screen(candidates: dict[str, dict], *,
                         decision_time: str,
                         market_health: dict | None = None,
                         sector_rotation: dict | None = None) -> dict:
    """Evaluate every candidate across all four horizons.

    ``candidates`` maps symbol -> candidate contract (see
    ``evaluate_candidate``). Returns independent per-horizon outputs plus
    ranked research views: ``ranked`` (all scored symbols by composite),
    ``top_20``, ``top_10_watchlist`` and ``top_5_profiles``. Rankings are
    research-only and withheld symbols are never imputed.
    """
    if not isinstance(candidates, dict):
        raise ValueError("candidates_must_be_object")
    cutoff = _aware(decision_time)
    if cutoff is None:
        raise ValueError("decision_time_must_be_timezone_aware")

    if cutoff > datetime.now(timezone.utc):
        raise ValueError("future_decision_time")

    # Optional validated market context: when the caller supplies a
    # market-health snapshot, its regime fills candidates' missing
    # market_regime gate as caller-attested context (never trusted).
    market_regime = None
    if isinstance(market_health, dict):
        health = market_health.get("market_health") or market_health
        regime = health.get("regime") if isinstance(health, dict) else None
        if isinstance(regime, str) and regime:
            market_regime = regime

    per_symbol: dict[str, dict] = {}
    for symbol, candidate in candidates.items():
        if not isinstance(candidate, dict):
            per_symbol[symbol] = {
                "symbol": symbol,
                "horizons": {
                    h: {
                        "horizon": h, "symbol": symbol,
                        "status": "withheld",
                        "horizon_action": "NO_TRADE",
                        "reasons": ["evaluation_error:candidate_not_object"],
                        "research_only": True,
                        "production_eligible": False,
        "buy_authorized": False,
                        "probability": None,
                    } for h in HORIZONS},
                "independent_horizon_evaluation": True,
                "recommendation_copied_across_horizons": False,
            }
            continue
        cand = dict(candidate)
        cand["symbol"] = symbol
        sector_ev = _sector_participation_evidence(cand, sector_rotation)
        horizons_out = {}
        for horizon in HORIZONS:
            try:
                horizons_out[horizon] = evaluate_candidate(
                    cand, horizon=horizon, decision_time=decision_time,
                    market_regime=market_regime,
                    sector_evidence=sector_ev)
            except Exception as exc:  # never crash the screen
                horizons_out[horizon] = {
                    "horizon": horizon, "symbol": symbol,
                    "status": "withheld",
                    "horizon_action": "NO_TRADE",
                    "reasons": [f"evaluation_error:{type(exc).__name__}"],
                    "research_only": True, "production_eligible": False,
        "buy_authorized": False,
                    "probability": None,
                }
        per_symbol[symbol] = {
            "symbol": symbol,
            "horizons": horizons_out,
            "independent_horizon_evaluation": True,
            "recommendation_copied_across_horizons": False,
        }

    # Research ranking: best available composite across technical
    # horizons; withheld/insufficient coverage sorts last and is labelled.
    def best_composite(entry):
        best = None
        for horizon in TECHNICAL_HORIZONS:
            score = entry["horizons"][horizon].get("score") or {}
            comp = score.get("composite_score")
            if comp is not None and (best is None or comp > best):
                best = comp
        return best if best is not None else -1.0

    ranked_symbols = sorted(
        ((symbol, entry) for symbol, entry in per_symbol.items()
         if any((entry["horizons"][horizon].get("score") or {}).get(
             "composite_score") is not None for horizon in TECHNICAL_HORIZONS)),
        key=lambda kv: best_composite(kv[1]), reverse=True,
    )
    ranked_symbols = [symbol for symbol, _ in ranked_symbols]

    def horizon_score(entry, horizon):
        return (entry["horizons"][horizon].get("score") or {})

    ranked = []
    for symbol in ranked_symbols:
        entry = per_symbol[symbol]
        technical_scores = [
            horizon_score(entry, h).get("composite_score")
            for h in TECHNICAL_HORIZONS]
        technical_scores = [s for s in technical_scores if s is not None]
        coverage = next(
            (horizon_score(entry, h).get("coverage_status")
             for h in TECHNICAL_HORIZONS
             if horizon_score(entry, h).get("coverage_status")),
            "unavailable")
        ranked.append({
            "symbol": symbol,
            "best_composite_score": max(technical_scores)
            if technical_scores else None,
            "horizon_actions": {
                h: entry["horizons"][h]["horizon_action"]
                for h in HORIZONS},
            "coverage_status": coverage,
        })
    scored = [r for r in ranked
              if r["best_composite_score"] is not None]
    top_20 = scored[:20]
    top_10_watchlist = [
        r for r in scored
        if r["coverage_status"] in {"complete", "provisional"}][:10]
    top_5_profiles = []
    for symbol in [r["symbol"] for r in top_10_watchlist[:5]]:
        entry = per_symbol[symbol]
        top_5_profiles.append({
            "symbol": symbol,
            "horizons": {
                h: {
                    "action": entry["horizons"][h]["horizon_action"],
                    "status": entry["horizons"][h]["status"],
                    "score": (entry["horizons"][h].get("score") or {})
                    .get("composite_score"),
                    "coverage_status": (entry["horizons"][h].get("score")
                                        or {}).get("coverage_status"),
                    "rating": (entry["horizons"][h].get("score") or {})
                    .get("rating"),
                    "trade_plan_status": (
                        (entry["horizons"][h].get("trade_plan") or {})
                        .get("status")),
                } for h in HORIZONS},
            "risk_gate_hard_blocks": {
                h: (entry["horizons"][h].get("risk_gates") or {}).get("hard_blocks", [])
                for h in HORIZONS},
        })

    return {
        "mode": "research_only",
        "decision_time": decision_time,
        "symbols_evaluated": len(per_symbol),
        "symbols_scored": len(scored),
        "symbols_withheld": len(per_symbol) - len(scored),
        "per_symbol": per_symbol,
        "ranked": scored,
        "top_20": top_20,
        "top_10_watchlist": top_10_watchlist,
        "top_5_profiles": top_5_profiles,
        "market_health_context": market_health,
        "sector_rotation_context": sector_rotation,
        "policy": "independent_horizon_evaluation_fail_closed_"
                  "no_cross_horizon_recommendation_copying",
        "production_eligible": False,
        "buy_authorized": False,
        "probability": None,
        "disclaimer": "Research-only composite view. Component scores are "
                      "not calibrated probabilities; BUY-class actions "
                      "require complete coverage and all gates. No "
                      "production recommendation is authorized.",
    }


def evaluate_reviewed_candidate(*, symbol: str, horizon: str, decision_cutoff: str,
                                record_ids: list[str], **server_config: Any) -> dict:
    """Internal server-only selector path; reuse the signed snapshot evaluator.

    Deliberately do not derive composite scores, trade plans or BUY prerequisites
    from the descriptive reviewed gates. Full production feature qualification
    is still absent. The HTTP boundary never supplies server_config.
    """
    from .reviewed_risk_snapshot import evaluate_reviewed_risk_snapshot

    snapshot = evaluate_reviewed_risk_snapshot(
        symbol=symbol, horizon=horizon, decision_cutoff=decision_cutoff,
        record_ids=record_ids, **server_config,
    )
    price_features = snapshot.get("reviewed_price_features") or {}
    return {
        "reason": snapshot["reason"],
        "price_history_last_session": price_features.get("last_session"),
        "latest_verified_session": snapshot.get("latest_verified_session"),
        "price_history_coverage_status": price_features.get("session_coverage_status"),
        "named_gate_research": {
            name: item["research_status"]
            for name, item in snapshot["named_gate_research"].items()
        },
        "evidence_count": len(snapshot["evidence"]),
        "decision": "NO_TRADE",
        "research_only": True,
        "production_eligible": False,
        "buy_authorized": False,
    }

"""Evidence-backed investment-horizon (6-24 month) research plan.

Every output level is derived only from explicitly verified, point-in-time
evidence supplied by the caller. Unsupported or unverified inputs stay
unavailable — nothing is interpolated, extrapolated or defaulted. Long-term
analysis uses session-window evidence, not short-term trading assumptions.

Horizon convention: investment = 126-504 trading sessions (~6-24 months),
matching horizon_outcomes.HORIZONS. This module produces research geometry
only; it is not an recommendation, order or performance claim.
"""
from __future__ import annotations

from math import isfinite
from datetime import date

HORIZON = "investment"
MIN_TREND_WINDOW_SESSIONS = 126   # ~6 months of sessions minimum
MIN_PLAN_SESSION_SPAN = 126

REQUIRED_EVIDENCE = (
    "fundamentals", "long_term_trend", "valuation",
    "corporate_actions", "support_resistance",
)


def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if isfinite(value) else None


def _verified(item):
    return isinstance(item, dict) and item.get("status") == "verified"


def _missing(evidence):
    missing = []
    for name in REQUIRED_EVIDENCE:
        item = (evidence or {}).get(name)
        if name == "corporate_actions":
            # clear bill is itself a verified state
            ok = _verified(item) or (
                isinstance(item, dict)
                and item.get("status") == "verified_clear")
        else:
            ok = _verified(item)
        if not ok:
            missing.append(name)
    return missing


def _levels(evidence, decision_session):
    """Return point-in-time support and nearest resistance geometry."""
    sr = (evidence or {}).get("support_resistance") or {}
    zones = sr.get("zones")
    if not isinstance(zones, list):
        return None, None, None, None
    try:
        cutoff = date.fromisoformat(str(decision_session))
    except (TypeError, ValueError):
        return None, None, None, None
    support, resistance = [], []
    for zone in zones:
        if not isinstance(zone, dict):
            return None, None, None, None
        dates = zone.get("evidence_dates")
        if not isinstance(dates, list) or not dates:
            continue
        parsed_dates = []
        for value in dates:
            try:
                parsed_dates.append(date.fromisoformat(str(value)))
            except (TypeError, ValueError):
                parsed_dates = []
                break
        if not parsed_dates:
            continue
        visible_dates = [d for d in parsed_dates if d <= cutoff]
        if not visible_dates:
            continue
        bounds = _num(zone.get("low")), _num(zone.get("high"))
        lo, hi = bounds
        if lo is None or hi is None or lo <= 0 or hi < lo:
            return None, None, None, None
        item = {"low": lo, "high": hi, "evidence_date": max(visible_dates)}
        if zone.get("kind") == "support":
            support.append(item)
        elif zone.get("kind") == "resistance":
            resistance.append(item)
    if not support or not resistance:
        return None, None, None, None
    latest_support_date = max(z["evidence_date"] for z in support)
    latest_supports = [z for z in support
                       if z["evidence_date"] == latest_support_date]
    selected = max(latest_supports,
                   key=lambda z: (z["high"] - z["low"], z["high"]))
    s_lo, s_hi = selected["low"], selected["high"]
    r_above = [z for z in resistance if z["low"] > s_hi]
    if not r_above:
        return s_lo, s_hi, None, None
    nearest = min(r_above, key=lambda z: (z["low"], -z["high"]))
    return s_lo, s_hi, nearest["low"], nearest["high"]


def investment_plan(evidence: dict | None, *, decision_session: str | None = None) -> dict:
    """Build a 6-24 month investment research plan from verified evidence.

    evidence keys (all optional; unverified/missing -> unavailable):
      fundamentals:        {status:'verified', summary:str, ...}
      long_term_trend:     {status:'verified', direction:'up'|'down'|'range',
                            window_sessions:int>=126}
      valuation:           {status:'verified', metric:str,
                            vs_own_history:'cheap'|'fair'|'rich'|str}
      corporate_actions:   {status:'verified_clear'} or
                           {status:'verified', restrictions:[...]}
      support_resistance:  {status:'verified', zones:[{kind,low,high,
                            evidence_dates:[...]}]}
    """
    base = {
        "horizon": HORIZON,
        "horizon_sessions": [MIN_PLAN_SESSION_SPAN, 504],
        "classification": "research_only",
        "production_approved": False,
        "action": "NO_TRADE",
        "plan_status": "unavailable",
        "decision_session": decision_session,
        "entry_accumulation_range": None,
        "structural_invalidation": None,
        "exit_objectives": [],
        "reward_risk": None,
        "confidence": "unavailable",
        "data_quality": {"coverage_pct": 0.0,
                         "missing_components": list(REQUIRED_EVIDENCE)},
        "unsupported": [],
        "limitations": [
            "Research geometry only; not an recommendation or order.",
            "Long-term plan; short-term trading assumptions excluded.",
            "Every level requires verified point-in-time evidence."],
    }
    ev = evidence if isinstance(evidence, dict) else {}
    missing = _missing(ev)
    verified_count = len(REQUIRED_EVIDENCE) - len(missing)
    coverage = round(100.0 * verified_count / len(REQUIRED_EVIDENCE), 2)
    base["data_quality"] = {
        "coverage_pct": coverage,
        "verified_components": [n for n in REQUIRED_EVIDENCE
                                if n not in missing],
        "missing_components": missing,
    }
    if missing:
        base["plan_status"] = "evidence_incomplete"
        base["unsupported"] = missing
        return base
    if decision_session is None:
        base["plan_status"] = "evidence_incomplete"
        base["unsupported"] = ["decision_session_required"]
        return base
    try:
        decision_session = date.fromisoformat(str(decision_session)).isoformat()
    except (TypeError, ValueError):
        base["plan_status"] = "evidence_incomplete"
        base["unsupported"] = ["decision_session_invalid"]
        return base
    base["decision_session"] = decision_session

    trend = ev["long_term_trend"]
    window = trend.get("window_sessions")
    if (not isinstance(window, int) or isinstance(window, bool)
            or window < MIN_TREND_WINDOW_SESSIONS):
        base["plan_status"] = "evidence_incomplete"
        base["unsupported"] = ["long_term_trend_window"]
        return base
    direction = trend.get("direction")
    if direction not in {"up", "down", "range"}:
        base["plan_status"] = "evidence_incomplete"
        base["unsupported"] = ["long_term_trend_direction"]
        return base

    ca = ev["corporate_actions"]
    restrictions = ca.get("restrictions") or []
    if restrictions:
        base["plan_status"] = "restricted"
        base["unsupported"] = ["corporate_action_restrictions"]
        base["corporate_action_restrictions"] = list(restrictions)
        return base

    s_lo, s_hi, r_lo, r_hi = _levels(ev, decision_session)
    if s_lo is None:
        base["plan_status"] = "evidence_incomplete"
        base["unsupported"] = ["support_resistance_zones"]
        return base

    # Entry/accumulation range: verified support band only. No premium
    # chasing — accumulation is bounded by structural support.
    entry_lo, entry_hi = s_lo, s_hi
    base["entry_accumulation_range"] = {
        "low": entry_lo, "high": entry_hi,
        "basis": "verified_support_zone",
    }
    # Structural invalidation: decisive break below the accumulation
    # band (long-term higher-low violation), not a short-term stop.
    invalidation_price = s_lo
    base["structural_invalidation"] = {
        "condition": "sustained_close_below_support_zone",
        "price": invalidation_price,
        "basis": "long_term_support_break",
    }
    # Exit objectives: verified resistance zones only.
    objectives = []
    if r_lo is not None:
        objectives.append({"kind": "resistance_zone",
                           "low": r_lo, "high": r_hi})
    base["exit_objectives"] = objectives

    # Reward/risk only where fully justified by verified geometry:
    # risk = accumulation midpoint - invalidation; reward = nearest
    # verified resistance midpoint - accumulation midpoint.
    if r_lo is not None:
        mid_entry = (entry_lo + entry_hi) / 2
        risk = mid_entry - invalidation_price
        reward = (r_lo + r_hi) / 2 - mid_entry
        if risk > 0 and reward > 0:
            base["reward_risk"] = round(reward / risk, 3)

    valuation = ev["valuation"]
    base["valuation_context"] = {
        "metric": valuation.get("metric"),
        "vs_own_history": valuation.get("vs_own_history"),
    }
    base["trend_context"] = {
        "direction": direction,
        "window_sessions": window,
    }
    base["fundamental_context"] = {
        "summary": (ev["fundamentals"].get("summary")
                    if isinstance(ev["fundamentals"].get("summary"), str)
                    else None),
    }

    if direction == "down":
        # Downtrend + investment horizon: accumulation only justified
        # with explicit reversal evidence the caller must supply; the
        # plan stays research-only and flags the regime.
        base["regime_warning"] = "long_term_downtrend"
    base["confidence"] = ("moderate" if coverage == 100.0 and r_lo is not None
                          else "low")
    base["plan_status"] = "research_plan"
    # Even a fully-evidenced plan is research geometry: action stays
    # NO_TRADE unless the caller's upstream gates authorize more.
    base["action"] = "NO_TRADE"
    return base

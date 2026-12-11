"""TP-D research-only single-position execution scenarios.

No automatic admission, order submission, or production signals. Session
permissions are explicit caller scenarios, not verified exchange facts.
Only whole-position fixed-target exits are supported in this version.
"""
from datetime import date
from math import isfinite
from .trade_stop_research import _validated, _number, stop_candidates
from .trade_target_research import target_candidates
from .dated_execution_costs import scheduled_round_trip

VERSION = "tp-replay/2"

def combine_candidates(prefix, entry, stop_method, target_method, *,
                       stop_options=None, target_options=None):
    """Freeze geometry at the decision observation; never consume later bars."""
    stops = stop_candidates(prefix, entry, **(stop_options or {}))
    if stop_method not in stops["methods"]:
        raise ValueError("unknown stop method")
    selected = stops["methods"][stop_method]
    result = {"version": VERSION, "as_of": stops["as_of"],
              "entry": stops["entry"], "stop_method": stop_method,
              "target_method": target_method, "stop": selected["stop"],
              "target": None, "status": "unavailable",
              "research_only": True, "production_eligible": False,
              "actionable": False}
    if selected["stop"] is None:
        return dict(result, reason="stop_unavailable")
    targets = target_candidates(prefix, entry, selected["stop"],
                                **(target_options or {}))
    if target_method not in targets["methods"]:
        raise ValueError("unknown target method")
    target = targets["methods"][target_method]
    if target["target"] is None:
        return dict(result, reason="fixed_target_unavailable")
    return dict(result, status="candidate", target=target["target"],
                gross_rr=target["gross_rr"],
                stop_evidence_dates=selected["evidence_dates"],
                target_evidence_dates=target["evidence_dates"])

def simulate(rows, *, decision_date, entry, stop, target, permissions,
             quantity, pending_sessions, cost_schedule=None, max_holding_sessions=None):
    """Conservative daily-bar scenario, with explicit execution permissions.

    Each future observation requires buy/sell permission, capacity in shares,
    and a caller-supplied evidence reference. sell permissions must already
    encode position-specific settlement eligibility for the hypothetical
    purchase. No calendar, circuit, or settlement rule is inferred here.
    A triggered stop persists until sale is permitted. Ambiguous pre-entry
    stop/entry touches are withheld rather than counted as wins or losses.
    """
    _validated(rows)
    entry, stop, target = map(_number, (entry, stop, target))
    if not stop < entry < target:
        raise ValueError("invalid long geometry")
    if type(quantity) is not int or quantity <= 0:
        raise ValueError("whole positive quantity required")
    if type(pending_sessions) is not int or pending_sessions <= 0:
        raise ValueError("positive pending session limit required")
    if max_holding_sessions is not None and (type(max_holding_sessions) is not int or max_holding_sessions < 1):
        raise ValueError("invalid holding limit")
    cutoff = date.fromisoformat(str(decision_date)).isoformat()
    days = [str(r["date"]) for r in rows]
    if cutoff not in days:
        raise ValueError("decision observation absent")
    if not isinstance(permissions, dict):
        raise ValueError("explicit permission map required")
    out = {"version": VERSION, "classification": "hypothetical_execution_scenario",
           "decision_date": cutoff, "planned_entry": entry, "stop": stop,
           "target": target, "quantity": quantity, "status": "pending",
           "entry_date": None, "entry_price": None, "exit_date": None,
           "exit_price": None, "gross_pnl": None, "net_pnl": None,
           "net_return_pct": None, "net_r": None, "mae_r": None,
           "mfe_r": None, "events": [], "research_only": True,
           "production_eligible": False, "actionable": False,
           "limitations": ["Caller scenario permissions; no verified execution.",
                           "No missing-session or corporate-action certification.",
                           "Excursions exclude entry and exit candles because intraday order is unknown."]}
    fill = None
    entered = None
    stopped = False
    adverse = favorable = 0.0
    observed = 0
    held = 0
    timed_out = False
    def event(day, kind, **details):
        out["events"].append({"date": day, "type": kind, **details})
    def finish(day, price, reason):
        gross = (price-fill)*quantity
        out.update(status="closed_scenario", exit_date=day,
                   exit_price=price, exit_reason=reason, gross_pnl=gross)
        event(day, "scenario_exit", price=price, reason=reason)
        if cost_schedule is not None:
            try:
                costs = scheduled_round_trip(fill, price, quantity,
                    buy_date=entered, sell_date=day, schedule=cost_schedule)
                net, ret = costs.get("net_pnl"), costs.get("net_return_pct")
                if net is not None and ret is not None and isfinite(float(net)) and isfinite(float(ret)):
                    out.update(net_pnl=float(net), net_return_pct=float(ret),
                               net_r=float(net)/((fill-stop)*quantity),
                               cost_details=costs)
            except (ValueError, TypeError, ArithmeticError, KeyError) as exc:
                out["cost_status"] = "unavailable"
                out["cost_reason"] = str(exc)
        if out["net_pnl"] is None:
            out["cost_status"] = "unavailable"
        else:
            out["cost_status"] = "scenario_only"
        return out
    for row in rows[days.index(cutoff)+1:]:
        day = str(row["date"])
        p = permissions.get(day)
        if (not isinstance(p, dict) or type(p.get("buy")) is not bool
                or type(p.get("sell")) is not bool
                or type(p.get("capacity")) is not int or p["capacity"] < 0
                or not isinstance(p.get("evidence_ref"), str)
                or not p["evidence_ref"].strip()):
            event(day, "permission_missing")
            return dict(out, status="withheld", reason="execution_permission_missing")
        o,h,l,c,v = (float(row[k]) for k in ("open","high","low","close","volume"))
        capacity = min(p["capacity"], v) >= quantity
        if fill is None:
            observed += 1
            if l <= stop:
                event(day, "pre_entry_stop_touch")
                return dict(out, status="withheld" if h >= entry else "invalidated",
                            reason="ambiguous_entry_stop_order" if h >= entry else "pre_entry_invalidation")
            if h >= entry and p["buy"] and capacity:
                candidate = max(o, entry)
                if candidate >= target:
                    return dict(out, status="withheld", reason="gap_beyond_target")
                fill, entered = candidate, day
                out.update(status="open", entry_date=day, entry_price=fill)
                event(day, "scenario_entry", price=fill)
                if h >= target:
                    event(day, "entry_bar_target_not_executable")
                continue
            if h >= entry:
                event(day, "entry_blocked")
            if observed >= pending_sessions:
                return dict(out, status="expired")
            continue
        held += 1
        if max_holding_sessions is not None and held >= max_holding_sessions:
            timed_out = True
        can_sell = p["sell"] and capacity and day > entered
        if stopped or l <= stop:
            stopped = True
            if can_sell:
                # If a previous stop was blocked, exit at next permitted open.
                previously_blocked = any(e["type"]=="stop_blocked" for e in out["events"])
                return finish(day, o if previously_blocked else min(o,stop), "stop")
            event(day, "stop_blocked")
        elif timed_out:
            if can_sell:
                return finish(day, o, "holding_limit")
            event(day, "holding_limit_blocked")
        elif h >= target:
            if can_sell:
                # No favorable gap improvement assumed.
                return finish(day, target, "target")
            event(day, "target_blocked")
        risk = fill-stop
        adverse = max(adverse, max(0,fill-l)/risk)
        favorable = max(favorable, max(0,h-fill)/risk)
        out.update(mae_r=adverse, mfe_r=favorable)
    return out

def summarize(trades):
    """Net metrics for completed cost-resolved, nonoverlapping scenarios.

    Drawdown is in cumulative currency P&L, not portfolio equity percentage.
    Reject overlapping trades rather than invent shared-capital allocation.
    """
    complete = [t for t in trades if t.get("status")=="closed_scenario"
                and t.get("net_pnl") is not None and t.get("net_r") is not None]
    complete.sort(key=lambda t:t["entry_date"])
    if any(a["exit_date"] >= b["entry_date"] for a,b in zip(complete,complete[1:])):
        raise ValueError("overlapping trades require portfolio simulator")
    pnl = [float(t["net_pnl"]) for t in complete]
    r = [float(t["net_r"]) for t in complete]
    if not all(isfinite(x) for x in pnl+r):
        raise ValueError("nonfinite result")
    gains = sum(x for x in pnl if x>0)
    losses = -sum(x for x in pnl if x<0)
    cumulative = peak = drawdown = 0.0
    for x in pnl:
        cumulative += x
        peak = max(peak,cumulative)
        drawdown = max(drawdown,peak-cumulative)
    n = len(pnl)
    return {"classification":"scenario_metrics","research_only":True,
            "production_eligible":False,"sample_size":n,
            "excluded_count":len(trades)-n,
            "win_rate":sum(x>0 for x in pnl)/n if n else None,
            "net_expectancy_r":sum(r)/n if n else None,
            "profit_factor":gains/losses if losses else None,
            "max_realized_drawdown_currency":drawdown if n else None,
            "total_net_pnl":sum(pnl) if n else None}

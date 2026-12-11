"""Experimental multi-exit replay, isolated from production recommendations.

Dated scenario costs allocate a single acquisition across individual sale legs.
"""
from decimal import Decimal, ROUND_FLOOR
from math import isfinite
from .trade_stop_research import _validated, _number, atr
from .trade_lot_costs import lot_costs

VERSION = "tp-advanced/2"

def allocate(quantity, fractions):
    """Largest-remainder whole-share allocation, stable ties by target order."""
    if type(quantity) is not int or quantity < 1:
        raise ValueError("positive integer quantity required")
    if not isinstance(fractions, (tuple,list)) or not fractions:
        raise ValueError("fractions required")
    weights=[Decimal(str(_number(f))) for f in fractions]
    if sum(weights)!=1:
        raise ValueError("fractions must sum to one")
    exact=[quantity*f for f in weights]
    result=[int(x.to_integral_value(rounding=ROUND_FLOOR)) for x in exact]
    order=sorted(range(len(weights)),key=lambda i:(-(exact[i]-result[i]),i))
    for i in order[:quantity-sum(result)]:
        result[i]+=1
    if any(x==0 for x in result):
        raise ValueError("quantity too small for all partial targets")
    return result

def simulate_advanced(rows, *, decision_date, entry, stop, quantity,
                      permissions, pending_sessions, max_holding_sessions,
                      targets=None, fractions=None, trailing=None,
                      atr_period=14, atr_multiple=3.0, chandelier_window=22,
                      break_even_after_first=False, cost_schedule=None):
    """Caller scenario permissions, not evidence of executable orders.

    Targets are fixed at decision time. Trailing updates are computed at
    completed closes and take effect only on the following observation.
    All stop exits require capacity for the full remaining position.
    """
    _validated(rows)
    entry,stop=map(_number,(entry,stop))
    if stop>=entry:
        raise ValueError("invalid stop")
    if type(quantity) is not int or quantity<1:
        raise ValueError("invalid quantity")
    if any(type(x) is not int or x<1 for x in (pending_sessions,max_holding_sessions,atr_period,chandelier_window)):
        raise ValueError("invalid periods")
    multiple=_number(atr_multiple)
    if trailing not in (None,"atr_close","chandelier") or type(break_even_after_first) is not bool:
        raise ValueError("invalid trailing policy")
    prices=[_number(x) for x in (targets or [])]
    if prices!=sorted(set(prices)) or any(x<=entry for x in prices):
        raise ValueError("invalid targets")
    if not prices and trailing is None:
        raise ValueError("exit policy required")
    if prices:
        allocations=allocate(quantity,fractions if fractions is not None else [1])
        if len(allocations)!=len(prices):
            raise ValueError("allocation count mismatch")
    else:
        allocations=[]
        if fractions:
            raise ValueError("fractions without targets")
    days=[str(r["date"]) for r in rows]
    if decision_date not in days or not isinstance(permissions,dict):
        raise ValueError("decision or permissions missing")
    result={"version":VERSION,"classification":"hypothetical_execution_scenario",
            "decision_date":decision_date,"planned_entry":entry,"stop":stop,
            "quantity":quantity,"remaining_quantity":0,"status":"pending",
            "entry_date":None,"entry_price":None,"exit_date":None,
            "gross_pnl":None,"net_pnl":None,"net_r":None,
            "cost_status":"unavailable",
            "events":[],"exits":[],"research_only":True,
            "production_eligible":False,"actionable":False,
            "limitations":["No certified settlement, liquidity, or session evidence.",
                           "Net results require complete dated cost inputs; tax is a scenario.",
                           "No guaranteed fills; daily-bar sequence is uncertain."]}
    fill=None
    remaining=0
    active_stop=stop
    next_target=0
    held=0
    forced=None
    def log(day,kind,**kw):
        result["events"].append({"date":day,"type":kind,**kw})
    def exit_qty(day,price,qty,reason):
        nonlocal remaining
        remaining-=qty
        result["remaining_quantity"]=remaining
        result["exits"].append({"date":day,"price":price,"quantity":qty,"reason":reason})
        log(day,"scenario_exit",price=price,quantity=qty,reason=reason)
        result["gross_pnl"]=sum((x["price"]-fill)*x["quantity"] for x in result["exits"])
        if not remaining:
            result.update(status="closed_scenario",exit_date=day,exit_reason=reason)
            if cost_schedule is not None:
                try:
                    costs=lot_costs(fill,quantity,result["entry_date"],result["exits"],cost_schedule)
                    result.update(cost_details=costs,net_pnl=costs["net_pnl"],
                                  net_return_pct=costs["net_return_pct"],
                                  net_r=costs["net_pnl"]/((fill-stop)*quantity),
                                  cost_status="scenario_only")
                except (ValueError, TypeError, ArithmeticError, KeyError) as exc:
                    result["cost_reason"]=str(exc)
    start=days.index(decision_date)
    for i in range(start+1,len(rows)):
        row=rows[i]
        day=days[i]
        p=permissions.get(day)
        if (not isinstance(p,dict) or type(p.get("buy")) is not bool
            or type(p.get("sell")) is not bool or type(p.get("capacity")) is not int
            or p["capacity"]<0 or not isinstance(p.get("evidence_ref"),str)
            or not p["evidence_ref"].strip()):
            return dict(result,status="withheld",reason="execution_permission_missing")
        o,h,l,c,v=(float(row[k]) for k in ("open","high","low","close","volume"))
        capacity=min(p["capacity"],int(v))
        if fill is None:
            if l<=stop:
                return dict(result,status="withheld" if h>=entry else "invalidated",
                            reason="ambiguous_entry_stop_order" if h>=entry else "pre_entry_invalidation")
            if h>=entry and p["buy"] and capacity>=quantity:
                candidate=max(o,entry)
                if prices and candidate>=prices[0]:
                    return dict(result,status="withheld",reason="gap_beyond_first_target")
                fill=candidate
                remaining=quantity
                result.update(status="open",entry_date=day,entry_price=fill,
                              remaining_quantity=remaining)
                log(day,"scenario_entry",price=fill,quantity=quantity)
                continue
            if i-start>=pending_sessions:
                return dict(result,status="expired")
            continue
        held+=1
        # A previously queued stop or time exit executes at the next
        # permitted opening. Do not use a later same-day low for its price.
        if forced:
            if p["sell"] and capacity>=remaining:
                exit_qty(day,o,remaining,forced)
                return result
            log(day,"forced_exit_blocked",reason=forced)
            continue
        if held>=max_holding_sessions:
            forced="holding_limit"
            if p["sell"] and capacity>=remaining:
                exit_qty(day,o,remaining,forced)
                return result
            log(day,"holding_limit_blocked")
            continue
        if l<=active_stop:
            forced="stop"
            if p["sell"] and capacity>=remaining:
                exit_qty(day,min(o,active_stop),remaining,forced)
                return result
            log(day,"stop_blocked",stop=active_stop)
            continue
        # On an unambiguous target candle, consume capacity once across legs.
        while next_target<len(prices) and h>=prices[next_target]:
            qty=allocations[next_target]
            if not p["sell"] or capacity<qty:
                log(day,"target_blocked",target_index=next_target+1)
                break
            exit_qty(day,prices[next_target],qty,"target_"+str(next_target+1))
            capacity-=qty
            next_target+=1
            if remaining==0:
                return result
        revised=active_stop
        if break_even_after_first and next_target>0:
            revised=max(revised,fill)
        if trailing:
            a=atr(rows[:i+1],atr_period)
            if a:
                anchor=c if trailing=="atr_close" else (
                    max(float(r["high"]) for r in rows[i-chandelier_window+1:i+1])
                    if i+1>=chandelier_window else None)
                if anchor is not None:
                    revised=max(revised,anchor-multiple*a)
        if isfinite(revised) and revised>active_stop:
            # A close already below the proposed level queues a next-open exit.
            active_stop=revised
            log(day,"stop_ratchet",stop=active_stop,effective="next_observation")
            if c<=active_stop:
                forced="stop"
    result["active_stop"]=active_stop
    return result

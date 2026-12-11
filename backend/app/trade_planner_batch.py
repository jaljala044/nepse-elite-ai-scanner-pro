"""Research comparison; deliberately no automatic strategy selection."""
from itertools import product
from collections import Counter
from datetime import date
from .trade_entry_research import entry_candidates, METHODS as ENTRIES, VERSION as ENTRY_VERSION
from .trade_stop_research import _validated, stop_candidates, METHODS as STOPS, VERSION as STOP_VERSION
from .trade_target_research import target_candidates, METHODS as TARGETS, VERSION as TARGET_VERSION
from .trade_planner_replay import simulate, summarize, VERSION as REPLAY_VERSION
from .trade_planner_advanced import simulate_advanced, allocate, VERSION as ADVANCED_VERSION
from .trade_lot_costs import VERSION as LOT_COST_VERSION

VERSION = "tp-batch/2"

def registry():
    return [{"id":"/".join((VERSION,e,s,t)), "entry":e,"stop":s,"target":t,
             "supported":e!="E05"}
            for e,s,t in product(ENTRIES,STOPS,TARGETS)]

def run_batch(rows, *, combinations, decision_dates, permissions_by_decision,
              quantity, pending_sessions, max_holding_sessions, cost_schedule=None,
              regime_by_decision=None):
    """Independent nonoverlapping positions per configuration.

    Caller supplies permission maps specific to each decision scenario.
    Only one position/pending order per configuration. Unresolved positions
    block subsequent decisions. All metrics remain hypothetical.
    """
    _validated(rows)
    if not isinstance(combinations,list) or not 1<=len(combinations)<=100:
        raise ValueError("select 1 to 100 preregistered combinations")
    known={r["id"]:r for r in registry()}
    if len(set(combinations))!=len(combinations) or any(k not in known for k in combinations):
        raise ValueError("invalid or duplicate combination")
    dates=[str(r["date"]) for r in rows]
    if not isinstance(decision_dates,list) or decision_dates!=sorted(set(decision_dates)) or any(d not in dates for d in decision_dates):
        raise ValueError("ordered unique decision observations required")
    if not isinstance(permissions_by_decision,dict):
        raise ValueError("decision-specific permissions required")
    if type(max_holding_sessions) is not int or max_holding_sessions<1:
        raise ValueError("holding limit required")
    cache={}
    reports=[]
    for key in combinations:
        spec=known[key]
        trades=[]
        counts=Counter()
        blocked_until=None
        for day in decision_dates:
            if not spec["supported"]:
                counts["unsupported_policy"]+=1
                continue
            if blocked_until is not None and day<=blocked_until:
                counts["overlap_blocked"]+=1
                continue
            i=dates.index(day)
            prefix=rows[:i+1]
            if day not in cache:
                cache[day]=entry_candidates(prefix)
            candidate=cache[day]["methods"][spec["entry"]]
            entry=candidate["entry_reference"]
            if entry is None:
                counts["entry_unavailable"]+=1
                continue
            stop=stop_candidates(prefix,entry)["methods"][spec["stop"]]["stop"]
            if stop is None:
                counts["stop_unavailable"]+=1
                continue
            objective=target_candidates(prefix,entry,stop)["methods"][spec["target"]]
            params=dict(decision_date=day,entry=entry,stop=stop,
                        permissions=permissions_by_decision.get(day,{}),quantity=quantity,
                        pending_sessions=pending_sessions,max_holding_sessions=max_holding_sessions,
                        cost_schedule=cost_schedule)
            if spec["target"]=="T09" and objective["status"]=="candidate":
                fractions=[x["fraction"] for x in objective["objectives"]]
                try:
                    allocate(quantity,fractions)
                except ValueError:
                    counts["allocation_unavailable"]+=1
                    continue
                trade=simulate_advanced(rows,**params,targets=[x["price"] for x in objective["objectives"]],fractions=fractions)
            elif spec["target"]=="T10":
                trade=simulate_advanced(rows,**params,trailing="chandelier",
                                        chandelier_window=objective["parameters"]["window"],
                                        atr_multiple=objective["parameters"]["multiple"])
            elif objective["target"] is not None:
                trade=simulate(rows,**params,target=objective["target"])
            else:
                counts["target_unavailable"]+=1
                continue
            regime=(regime_by_decision or {}).get(day,"unknown")
            if regime not in ("bull","sideways","bear","unknown"):
                regime="unknown"
            trade["regime"]=regime
            trade["combination_id"]=key
            trades.append(trade)
            counts[trade["status"]]+=1
            # Never open a new scenario while a prior one could still be active.
            blocked_until=trade["exit_date"] or (dates[-1] if trade["status"] in ("open","pending","withheld") else
                           trade["events"][-1]["date"] if trade["events"] else dates[min(i+pending_sessions,len(dates)-1)])
        reports.append({"configuration":spec,"counts":dict(counts),"trades":trades,
                        "metrics":summarize(trades),
                        "regime_metrics":{r:summarize([t for t in trades if t["regime"]==r])
                                          for r in ("bull","sideways","bear","unknown")}})
    return {"version":VERSION,"entry_version":ENTRY_VERSION,"stop_version":STOP_VERSION,
            "target_version":TARGET_VERSION,"replay_version":REPLAY_VERSION,
            "advanced_version":ADVANCED_VERSION,"lot_cost_version":LOT_COST_VERSION,
            "reports":reports,"research_only":True,"production_eligible":False,
            "actionable":False,"winner":None,
            "limitations":["Caller regime labels and execution permissions are not certified.",
                           "No portfolio or shared-capital simulation.",
                           "No selection or optimization performed."]}

def walk_forward_windows(dates, *, train, test, embargo):
    """Nonoverlapping test windows; embargo in observation units.
    Does not fit or select a strategy. Caller must enforce label maturity.
    """
    if not isinstance(dates,list) or dates!=sorted(set(dates)):
        raise ValueError("ordered unique dates required")
    if any(date.fromisoformat(d).isoformat()!=d for d in dates):
        raise ValueError("invalid date")
    if any(type(v) is not int for v in (train,test,embargo)) or min(train,test)<1 or embargo<0:
        raise ValueError("invalid window")
    out=[]
    for start in range(0,len(dates)-train-embargo-test+1,test):
        split=start+train
        out.append({"train":dates[start:split],"embargo":dates[split:split+embargo],
                    "test":dates[split+embargo:split+embargo+test]})
    return out

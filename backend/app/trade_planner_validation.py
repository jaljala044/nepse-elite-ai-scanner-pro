"""Research-only PIT binding and independently bounded fold evaluation.

Reviewed evidence and calendar records must originate from a trusted server
context. This internal helper is not an upload admission or API endpoint.
Execution permissions, regime labels and costs remain scenario assumptions.
"""
from datetime import date, datetime, time
from zoneinfo import ZoneInfo
from hashlib import sha256
import json
from .scanner_eligibility import assess
from .historical_replay import calendar_as_of
from .trade_stop_research import _validated
from .trade_planner_batch import run_batch, walk_forward_windows

VERSION = "tp-validation/1"
HORIZONS = {"t_plus_2":(3,5), "swing":(5,20),
            "positional":(20,126), "investment":(126,504)}

def _cutoff(day):
    return datetime.combine(date.fromisoformat(day),time.max,
                            ZoneInfo("Asia/Kathmandu")).isoformat()

def bind_history(symbol, rows, *, reviewed, calendar_records):
    """Require every row to pass its own day-end cutoff, not only final cutoff.

    No late-published record is silently backdated. Require a contiguous
    reviewed session calendar and one security identity and price basis.
    """
    _validated(rows)
    if not isinstance(symbol,str) or not symbol or symbol!=symbol.upper():
        raise ValueError("invalid symbol")
    days=[str(r["date"]) for r in rows]
    calendar=list(calendar_records)
    evidence=[]
    for row,day in zip(rows,days):
        issues=assess(symbol,[row],_cutoff(day),reviewed)
        if issues:
            raise ValueError("PIT binding failed: "+",".join(issues))
        record=reviewed[(symbol,day)]
        evidence.append({k:record[k] for k in (
            "security_id","source_id","source_payload_sha256",
            "evidence_id","available_at","price_basis_status",
            "corporate_action_evidence_id","session_evidence_id",
            "lifecycle_evidence_id")})
    for k in ("security_id","price_basis_status"):
        if len({r[k] for r in evidence})!=1:
            raise ValueError("mixed "+k)
    first=date.fromisoformat(days[0])
    for i,day in enumerate(days):
        sessions=calendar_as_of(calendar,date.fromisoformat(day),_cutoff(day),first)
        expected=[d.isoformat() for d in sessions if d>=first] if sessions is not None else None
        if expected!=days[:i+1]:
            raise ValueError("calendar coverage mismatch at "+day)
    payload={"symbol":symbol,"rows":[{k:str(r[k]) for k in
             ("date","open","high","low","close","volume")} for r in rows],
             "evidence":evidence,
             "calendar":[{k:str(r.get(k)) for k in
                ("date","status","available_at","evidence_id")} for r in calendar]}
    digest=sha256(json.dumps(payload,sort_keys=True,separators=(",",":"),
                             allow_nan=False).encode()).hexdigest()
    return {"version":VERSION,"dataset_sha256":digest,"symbol":symbol,
            "first_date":days[0],"last_date":days[-1],"row_count":len(rows),
            "status":"reviewed_history_bound","research_only":True,
            "production_eligible":False,
            "limitations":["Binding does not certify execution, costs or adjustment vintage.",
                           "Caller must use trusted reviewed evidence."]}

def evaluate_folds(symbol, rows, *, reviewed, calendar_records,
                   combinations, permissions_by_decision, quantity,
                   pending_sessions, horizon, max_holding_sessions,
                   train, test, embargo, cost_schedule=None,
                   regime_by_decision=None):
    """Evaluate preregistered combinations on strictly bounded folds.

    No automatic selection. Each fold starts flat; unresolved outcomes stay
    excluded. Earlier bars supply indicator warmup, never later outcomes.
    """
    if horizon not in HORIZONS:
        raise ValueError("unsupported horizon")
    lo,hi=HORIZONS[horizon]
    if type(max_holding_sessions) is not int or not lo<=max_holding_sessions<=hi:
        raise ValueError("holding period outside horizon scenario")
    if type(pending_sessions) is not int or pending_sessions<1:
        raise ValueError("invalid pending limit")
    binding=bind_history(symbol,rows,reviewed=reviewed,calendar_records=calendar_records)
    days=[str(r["date"]) for r in rows]
    windows=walk_forward_windows(days,train=train,test=test,embargo=embargo)
    folds=[]
    for w in windows:
        result={}
        for label in ("train","test"):
            end=w[label][-1]
            prefix=rows[:days.index(end)+1]
            # Deliberately truncate the input itself, not merely filter
            # reported outcomes after running against future candles.
            batch=run_batch(prefix,combinations=combinations,
                decision_dates=w[label],
                permissions_by_decision=permissions_by_decision,
                quantity=quantity,pending_sessions=pending_sessions,
                max_holding_sessions=max_holding_sessions,
                cost_schedule=cost_schedule,
                regime_by_decision=regime_by_decision)
            result[label]={"cutoff":end,"batch":batch}
        folds.append({"window":w,**result})
    return {"version":VERSION,"dataset":binding,"horizon":horizon,
            "folds":folds,"status":"scenario_only" if folds else "insufficient_history",
            "winner":None,"research_only":True,"production_eligible":False,
            "actionable":False,
            "limitations":["Fixed preregistered configurations; not fitted walk-forward optimization.",
                           "No cross-fold capital continuity or certified execution.",
                           "Investment horizon is a technical scenario, not fundamental qualification."]}

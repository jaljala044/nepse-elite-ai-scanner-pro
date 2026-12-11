"""TP-C experimental long exit candidates. No execution or recommendation."""
from math import isfinite
from datetime import date
from .trade_stop_research import _number, _validated
from .market_structure import detect_structure

VERSION = "tp-target-research/1"
METHODS = tuple(f"T{i:02d}" for i in range(1, 11))

def target_candidates(rows, entry, stop, *, resistance=None,
                      resistance_date=None, partial_fractions=(0.5, 0.3, 0.2),
                      chandelier_window=22, chandelier_multiple=3.0):
    """Compare fixed R, structural objectives and dynamic exit policies.

    Inputs are hypothetical. Only completed observed bars are consumed.
    A projected price is not a forecast or a verified liquidity level.
    """
    _validated(rows)
    entry, stop = _number(entry), _number(stop)
    if stop >= entry:
        raise ValueError("stop must be below entry")
    risk = entry-stop
    day = str(rows[-1]["date"])
    if not isinstance(partial_fractions, (tuple, list)) or len(partial_fractions) != 3:
        raise ValueError("three partial exit fractions required")
    fractions = tuple(_number(f) for f in partial_fractions)
    if abs(sum(fractions)-1) > 1e-12:
        raise ValueError("partial fractions must sum to one")
    multiple = _number(chandelier_multiple)
    if type(chandelier_window) is not int or not 1 <= chandelier_window <= 1000:
        raise ValueError("invalid chandelier window")
    results = {}
    def add(method, price, kind, dates=(), reason="objective_unavailable"):
        valid = price is not None and isfinite(price) and price > entry
        rr = (price-entry)/risk if valid else None
        valid = valid and isfinite(rr)
        results[method] = {
            "status": "candidate" if valid else "unavailable",
            "target": price if valid else None,
            "gross_rr": rr if valid else None,
            "meets_minimum_gross_rr": rr >= 2 if valid else None,
            "kind": kind, "evidence_dates": sorted(set(dates)),
            "reason": None if valid else reason,
        }
    for method, r in zip(METHODS[:4], (1.5,2,3,4)):
        add(method, entry+r*risk, "fixed_r_projection", [day])
    if resistance is not None:
        resistance = _number(resistance)
        if not isinstance(resistance_date,str) or date.fromisoformat(resistance_date)>date.fromisoformat(day):
            raise ValueError("valid nonfuture resistance date required")
    add("T05", resistance, "caller_supplied_resistance",
        [resistance_date] if resistance is not None else [])
    structure = detect_structure(rows, pivot_width=3)
    highs_by_day = {str(r["date"]):float(r["high"]) for r in rows}
    def untouched(price, formed):
        return all(high < price for d, high in highs_by_day.items() if d > formed)
    pivots = [e for e in structure["events"]
              if e["type"]=="swing_high" and e["level"]>entry
              and untouched(e["level"], e["date"])]
    pivot = min(pivots, key=lambda e:(e["level"],e["date"])) if pivots else None
    add("T06", pivot["level"] if pivot else None, "untouched_confirmed_swing_high",
        pivot["evidence_dates"] if pivot else [])
    pools = [e for e in structure["events"]
             if e["type"]=="equal_highs" and e["lower"]>entry
             and untouched(e["lower"],e["date"])]
    pool = min(pools,key=lambda e:(e["lower"],e["date"])) if pools else None
    add("T07", pool["lower"] if pool else None, "inferred_untouched_equal_highs",
        pool["evidence_dates"] if pool else [])
    # Projection is defined only for a currently identified dealing range.
    # It assumes a hypothetical breakout at its upper edge.
    dr = structure.get("dealing_range")
    projected = dr["upper"]+(dr["upper"]-dr["lower"]) if dr and entry>=dr["upper"] else None
    add("T08", projected, "measured_range_projection", dr["evidence_dates"] if projected else [])
    objectives = [entry+r*risk for r in (2,3,4)]
    valid = all(isfinite(p) and p>entry for p in objectives) and objectives==sorted(set(objectives))
    results["T09"] = {
        "status":"candidate" if valid else "unavailable",
        "kind":"partial_exit_policy", "target":None,
        "objectives":[{"price":p,"fraction":f,"gross_rr":r}
                      for p,f,r in zip(objectives,fractions,(2,3,4))] if valid else [],
        "gross_rr":None,
        "all_targets_hit_weighted_gross_rr":sum(f*r for f,r in zip(fractions,(2,3,4))) if valid else None,
        "reason":None if valid else "invalid_projection_geometry",
        "evidence_dates":[day],
    }
    results["T10"] = {
        "status":"policy_only", "kind":"chandelier_trailing_exit",
        "target":None, "gross_rr":None,
        "parameters":{"window":chandelier_window,"atr_period":14,"multiple":multiple},
        "reason":"requires_activated_position_and_execution_replay",
        "evidence_dates":[day],
    }
    return {"version":VERSION,"as_of":day,"entry":entry,"stop":stop,
            "risk_per_share":risk,"methods":results,"research_only":True,
            "production_eligible":False,"actionable":False,"probability":None,
            "limitations":["No source, calendar, PIT or corporate-action certification.",
                           "Gross objectives exclude costs and execution constraints.",
                           "Partial weighted R assumes all targets fill; not expected return.",
                           "No method has been selected as optimal."]}

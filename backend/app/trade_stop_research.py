"""TP-B: experimental long-stop candidates, not recommendations.

Uses completed observed bars only. No fill, price-basis, session, source,
corporate-action or eligibility certification is implied.
"""
from math import isfinite
from datetime import date
from .scanner import quality_errors
from .market_structure import detect_structure

VERSION = "tp-stop-research/1"
METHODS = ("S01", "S02", "S03", "S04", "S05", "S06", "S07", "S08", "S09", "S10")

def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("expected numeric input")
    if not isfinite(value) or value <= 0:
        raise ValueError("expected finite positive input")
    return float(value)

def _validated(rows):
    if not isinstance(rows, list) or not rows or quality_errors(rows):
        raise ValueError("invalid observed OHLCV")
    days = [date.fromisoformat(str(r["date"])) for r in rows]
    if days != sorted(days) or any(isinstance(r[k], bool) for r in rows
                                  for k in ("open","high","low","close","volume")):
        raise ValueError("invalid ordered OHLCV")
    return rows

def atr(rows, period=14):
    _validated(rows)
    if type(period) is not int or not 1 <= period <= 1000:
        raise ValueError("invalid ATR period")
    ranges = []
    for i, row in enumerate(rows):
        high, low = float(row["high"]), float(row["low"])
        prev = float(rows[i-1]["close"]) if i else None
        ranges.append(high-low if prev is None else
                      max(high-low, abs(high-prev), abs(low-prev)))
    if len(ranges) < period:
        return None
    value = sum(ranges[:period])/period
    for tr in ranges[period:]:
        value = (value*(period-1)+tr)/period
    return value if isfinite(value) and value > 0 else None

def stop_candidates(rows, entry, *, support_lower=None, support_date=None,
                    atr_period=14, structural_buffer=0.5,
                    fixed_pct=5.0, chandelier_window=22, chandelier_multiple=3.0):
    """Compare explicitly versioned hypotheses as of the last observed bar.

    S02 is caller-supplied research support, not independently verified.
    S10 is an initial Chandelier level, not an activated trailing stop.
    """
    _validated(rows)
    entry = _number(entry)
    buffer = _number(structural_buffer)
    pct = _number(fixed_pct)
    multiple = _number(chandelier_multiple)
    if pct >= 100 or type(chandelier_window) is not int or not 1 <= chandelier_window <= 1000:
        raise ValueError("invalid stop parameters")
    day = str(rows[-1]["date"])
    a = atr(rows, atr_period)
    structure = detect_structure(rows, pivot_width=3)
    lows = [e for e in structure["events"] if e["type"] == "swing_low"]
    pivot = lows[-1] if lows else None
    swing = pivot["level"] if pivot else None
    results = {}
    def add(method, price, source, evidence_dates=()):
        valid = price is not None and isfinite(price) and 0 < price < entry
        risk = entry-price if valid else None
        results[method] = {
            "status": "candidate" if valid else "unavailable",
            "stop": price if valid else None,
            "risk_per_share": risk,
            "risk_pct": risk/entry*100 if valid else None,
            "distance_atr": risk/a if valid and a else None,
            "source": source, "evidence_dates": sorted(set(evidence_dates)),
            "reason": None if valid else "missing_or_invalid_stop_geometry",
        }
    swing_dates = pivot["evidence_dates"] if pivot else []
    add("S01", swing, "latest_confirmed_swing_low", swing_dates)
    support = None
    support_dates = []
    if support_lower is not None:
        support = _number(support_lower)
        if not isinstance(support_date, str):
            raise ValueError("support date required")
        if date.fromisoformat(support_date) > date.fromisoformat(day):
            raise ValueError("future support date")
        support_dates = [support_date]
    add("S02", support, "caller_supplied_support_lower", support_dates)
    atr_dates = [str(r["date"]) for r in rows] if a else []
    add("S03", swing-buffer*a if swing is not None and a else None,
        "swing_low_minus_atr_buffer", swing_dates+atr_dates)
    for method, factor in zip(METHODS[3:8], (1.0,1.5,2.0,2.5,3.0)):
        add(method, entry-factor*a if a else None, f"{factor:g}_atr", atr_dates)
    add("S09", entry*(1-pct/100), "fixed_percentage_baseline", [day])
    chandelier = (max(float(r["high"]) for r in rows[-chandelier_window:])-multiple*a
                  if a and len(rows)>=chandelier_window else None)
    add("S10", chandelier, "initial_chandelier_level", atr_dates)
    return {"version": VERSION, "as_of": day, "entry": entry, "atr": a,
            "parameters": {"atr_period": atr_period, "structural_buffer": buffer,
                           "fixed_pct": pct, "chandelier_window": chandelier_window,
                           "chandelier_multiple": multiple, "pivot_width": 3},
            "methods": results, "research_only": True, "production_eligible": False,
            "actionable": False, "probability": None,
            "limitations": ["Observed bars only; no PIT or corporate-action certification.",
                            "No fill or stop execution is inferred.",
                            "No stop method has been selected as optimal."]}

def ratchet(previous_stop, candidate_stop):
    """Monotonic long trailing-stop geometry, not execution simulation."""
    return max(_number(previous_stop), _number(candidate_stop))

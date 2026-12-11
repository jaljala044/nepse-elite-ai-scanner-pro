"""Versioned experimental daily entry rules. No trade authorization.

These OHLCV proxies are not full Wyckoff, Minervini or SMC strategies.
The original EMA 9/55 strategy is maintained independently.
"""
from statistics import mean
from math import isfinite
from .trade_stop_research import _validated
from .market_structure import detect_structure

VERSION = "tp-entry-research/1"
METHODS = tuple(f"E{i:02d}" for i in range(1,11))

def ema(values, n):
    if type(n) is not int or n < 1:
        raise ValueError("invalid period")
    out = [None]*len(values)
    if len(values) >= n:
        out[n-1] = mean(values[:n])
        for i in range(n,len(values)):
            out[i] = out[i-1]+2/(n+1)*(values[i]-out[i-1])
    return out

def entry_candidates(rows):
    """Evaluate only the supplied completed-bar prefix.

    Candidates reference the current closing price or a future breakout
    threshold. Neither is an assumed fill. No regime or data certification.
    """
    _validated(rows)
    dates=[str(r["date"]) for r in rows]
    close=[float(r["close"]) for r in rows]
    high=[float(r["high"]) for r in rows]
    low=[float(r["low"]) for r in rows]
    vol=[float(r["volume"]) for r in rows]
    day=dates[-1]
    c=close[-1]
    structure=detect_structure(rows,pivot_width=3)
    events=structure["events"]
    today=[e for e in events if e["date"]==day]
    result={}
    def add(key, condition, price, kind, evidence=(), reason=None):
        valid=bool(condition and price is not None and isfinite(price) and price>0)
        result[key]={"status":"candidate" if valid else "unavailable",
                     "entry_reference":price if valid else None,
                     "kind":kind,"evidence_dates":sorted(set(evidence)|{day}) if valid else [],
                     "reason":None if valid else reason or "conditions_not_met"}
    bullish=[e for e in today if e["type"] in ("bos","choch") and e.get("direction")=="bullish"]
    b=bullish[-1] if bullish else None
    add("E01",b,c,"confirmed_swing_breakout_close",b["evidence_dates"] if b else [])
    # Retest a previously confirmed bullish break within ten observations.
    index={d:i for i,d in enumerate(dates)}
    prior=[e for e in events if e["type"] in ("bos","choch") and e.get("direction")=="bullish"
           and 1<=len(rows)-1-index[e["date"]]<=10]
    retest=None
    for e in reversed(prior):
        i=index[e["date"]]; level=e["level"]
        if all(x>level for x in close[i:-1]) and low[-1]<=level<=high[-1] and c>level:
            retest=e
            break
    add("E02",retest,c,"breakout_retest_close",retest["evidence_dates"]+dates[index[retest["date"]]:] if retest else [])
    sweeps=[e for e in today if e["type"]=="liquidity_sweep" and e.get("side")=="low"]
    sweep=sweeps[-1] if sweeps else None
    add("E03",sweep and c>float(rows[-1]["open"]),c,"support_reversal_proxy",sweep["evidence_dates"] if sweep else [])
    m=ema(close,20)
    pullback=len(rows)>=21 and m[-2] is not None and m[-1]>m[-2] and close[-2]>m[-2] and low[-1]<=m[-1]<c and c>float(rows[-1]["open"])
    add("E04",pullback,c,"rising_ema20_pullback",dates)
    add("E05",False,None,"original_ema9_55_external",reason="independent_strategy_integration_required")
    # Experimental contraction proxy, not Minervini's complete VCP.
    contraction=False
    if len(rows)>=41:
        widths=[(max(high[-41:-21])-min(low[-41:-21]))/mean(close[-41:-21]),
                (max(high[-21:-1])-min(low[-21:-1]))/mean(close[-21:-1])]
        avg=mean(vol[-21:-1])
        contraction=widths[1]<0.6*widths[0] and c>max(high[-21:-1]) and avg>0 and vol[-1]>=1.5*avg
    add("E06",contraction,c,"range_contraction_breakout_proxy",dates[-41:])
    # Sweep/reclaim proxy only; no accumulation claim.
    add("E07",sweep and len(rows)>=21 and mean(vol[-21:-1])>0 and vol[-1]>=1.5*mean(vol[-21:-1]),c,"spring_volume_proxy",dates[-21:]+(sweep["evidence_dates"] if sweep else []))
    prior_sweeps=[e for e in events if e["type"]=="liquidity_sweep" and e.get("side")=="low" and 1<=len(rows)-1-index[e["date"]]<=20]
    choch=next((e for e in bullish if e["type"]=="choch"),None)
    add("E08",choch and prior_sweeps,c,"sweep_then_bullish_choch_proxy",
        choch["evidence_dates"]+prior_sweeps[-1]["evidence_dates"] if choch and prior_sweeps else [])
    donchian=len(rows)>=56 and c>max(high[-56:-1])
    add("E09",donchian,c,"donchian55_close_breakout",dates[-56:])
    m50=ema(close,50)
    hybrid=len(rows)>=51 and b and m[-1]>m50[-1] and c>m[-1] and mean(vol[-21:-1])>0 and vol[-1]>=1.5*mean(vol[-21:-1])
    add("E10",hybrid,c,"price_volume_trend_proxy",dates)
    return {"version":VERSION,"as_of":day,"methods":result,
            "research_only":True,"production_eligible":False,"actionable":False,
            "probability":None,"limitations":["Observed daily bars only; no PIT certification.",
            "Entry references are not executable fills.",
            "E05 remains external; E06/E07/E08/E10 are experimental proxies."]}

"""Research-only ICT-style dealing ranges; not authenticated IPDA or order-book liquidity."""
from .scanner import quality_errors
from .market_structure import detect_structure
from .zone_lifecycle import zone_lifecycle

LOOKBACKS = (20, 40, 60)

def ipda_ranges(rows, *, eligible=False):
    result = {"status": "unavailable", "windows": {}, "production_score": None,
              "action": "NO TRADE", "method": "ipda_style_research_v1"}
    if not eligible:
        return dict(result, reason="eligibility_unverified")
    errors = quality_errors(rows)
    if errors or not rows:
        return dict(result, reason="invalid_or_empty_history", errors=errors)
    bars = sorted(rows, key=lambda r: str(r["date"]))
    events = detect_structure(bars)["events"]
    # Keep the existing formation-event schema, but derive lifecycle from
    # the shared engine rather than maintaining a second touch-only tracker.
    lifecycle = zone_lifecycle(bars, eligible=True)
    if lifecycle["status"] != "research_only":
        return dict(result, reason="zone_lifecycle_unavailable")
    states = {zone["zone_id"]: zone for zone in lifecycle["zones"]}
    active = {}
    for event in events:
        if event["type"] not in ("fvg", "order_block"):
            continue
        key = event["zone_id"]
        zone = states.get(key)
        if zone is None:
            return dict(result, reason="zone_lifecycle_identity_mismatch")
        if zone["state"] == "invalidated":
            continue
        active[key] = dict(event, lifecycle=zone["state"],
                           max_penetration=zone["max_penetration"],
                           touch_count=zone["touch_count"],
                           first_touch_date=zone["first_touch_date"],
                           last_touch_date=zone["last_touch_date"])
    # Retain the historical event stream for compatibility. A separate
    # current-level view excludes superseded pivots and close-through breaks.
    current_levels = {}
    for event in events:
        kind = event["type"]
        if kind in ("swing_high", "swing_low"):
            side = kind.removeprefix("swing_")
            current_levels[side] = event
        elif kind in ("bos", "choch"):
            side = "high" if event["direction"] == "bullish" else "low"
            level = current_levels.get(side)
            if level is not None and level["pivot_date"] == event["pivot_date"]:
                current_levels.pop(side)
    close = float(bars[-1]["close"])
    for n in LOOKBACKS:
        if len(bars) < n:
            result["windows"][str(n)] = {"status": "insufficient_history", "required": n}
            continue
        window = bars[-n:]
        start = str(window[0]["date"])
        low = min(float(r["low"]) for r in window)
        high = max(float(r["high"]) for r in window)
        mid = (low + high) / 2
        result["windows"][str(n)] = {
            "status": "observed", "start": start, "end": str(window[-1]["date"]),
            "observations": n, "low": low, "high": high, "equilibrium": mid,
            "location": "discount" if close < mid else "premium" if close > mid else "equilibrium",
            "zones": [z for z in active.values() if z["date"] >= start],
            "active_liquidity_levels": [e for e in current_levels.values() if e["date"] >= start],
            "liquidity_candidates": [e for e in events if e["date"] >= start and e["type"] in
                                     ("equal_highs", "equal_lows", "liquidity_sweep", "swing_high", "swing_low")],
        }
    return dict(result, status="research_only", as_of=str(bars[-1]["date"]),
                limitations=["Observed bars, not certified contiguous exchange sessions.",
                             "Chart levels are inferred, not verified orders.",
                             "Liquidity candidates are historical events; active liquidity levels are the latest unbroken confirmed pivots.",
                             "Zone lifecycle penetration is an OHLC proxy, not proof of continuous fills.",
                             "No predictive calibration or production recommendation."])

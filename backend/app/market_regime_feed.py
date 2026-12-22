"""T13 — market-regime feed adapter (Agent 6 interface).

Consumes verified market-intelligence regime rows (Agent-6
`agent6_market_regime_v3` schema: date, regime_v2,
health_score_0_100, score_coverage_weight, mandatory_health_ok) and
produces per-decision-date regime classifications compatible with
the backtest dashboard's SUPPORTED_REGIMES gate.

Rules:
- Only rows with a valid ISO date and a non-empty regime_v2 label
  are usable; malformed rows are rejected, never guessed.
- regime_v2 labels are mapped through REGIME_V2_MAP; unmapped labels
  become "unknown" — never silently coerced.
- Freshness is measured against the latest VERIFIED trading date
  supplied by the caller: CURRENT when the regime date equals it,
  STALE when older, UNKNOWN when no regime rows exist.
- Stale or missing regime evidence does NOT block trading decisions
  here; it only labels the regime bucket "unknown" so downstream
  regime-sensitive analytics never fabricate a classification.
"""
from __future__ import annotations

from datetime import date, datetime

# Agent-6 regime_v2 vocabulary -> dashboard SUPPORTED_REGIMES.
# Extend only with verified label evidence; unmapped -> "unknown".
REGIME_V2_MAP = {
    "bull": "bull", "bullish": "bull", "markup": "markup",
    "markup_phase": "markup",
    "accumulation": "accumulation", "accumulating": "accumulation",
    "sideways": "sideways", "range_bound": "sideways",
    "distribution": "distribution", "distributing": "distribution",
    "markdown": "markdown", "markdown_phase": "markdown",
    "correction": "correction", "corrective": "correction",
    "bear": "markdown", "bearish": "markdown",
}

SUPPORTED_REGIMES = {"bull", "accumulation", "markup", "sideways",
                     "distribution", "markdown", "correction"}


def _day(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if not isinstance(v, str):
        return None
    value = v.strip()
    try:
        if len(value) == 10:
            return date.fromisoformat(value)
        # Accept timestamps only when the complete timestamp is valid.
        return datetime.fromisoformat(
            value[:-1] + "+00:00" if value.endswith("Z") else value
        ).date()
    except (TypeError, ValueError):
        return None


def build_regime_lookup(rows, *, label_map=None):
    """rows: iterable of regime-feed dicts. Returns
    {date_iso: regime_label} plus a rejected-rows report."""
    mapping = REGIME_V2_MAP if label_map is None else label_map
    lookup, rejected, conflicted = {}, [], set()
    for r in rows or []:
        if not isinstance(r, dict):
            rejected.append({"reason": "row_malformed"})
            continue
        d = _day(r.get("date") or r.get("trade_date"))
        label = str(r.get("regime_v2") or r.get("regime") or "") \
            .strip().lower()
        if d is None:
            rejected.append({"reason": "date_invalid"})
            continue
        if not label:
            rejected.append({"date": str(d),
                             "reason": "regime_label_missing"})
            continue
        mapped = mapping.get(label, "unknown")
        if mapped not in SUPPORTED_REGIMES:
            mapped = "unknown"
        iso = d.isoformat()
        if iso in conflicted:
            rejected.append({"date": iso,
                             "reason": "date_already_conflicted"})
            continue
        if iso in lookup and lookup[iso] != mapped:
            lookup.pop(iso, None)
            conflicted.add(iso)
            rejected.append({"date": iso,
                             "reason": "conflicting_regime_rows"})
            continue
        lookup[iso] = mapped
    return {"by_date": lookup, "rejected": rejected,
            "row_count": len(lookup)}


def regime_for_date(lookup, decision_date, *, latest_verified_date=None):
    """Regime classification for a decision date plus freshness.

    Returns {"regime": <label|unknown>, "freshness":
    CURRENT|STALE|UNKNOWN, "regime_date": <iso|None>}.
    """
    by_date = (lookup or {}).get("by_date", {})
    iso = str(decision_date)[:10]
    regime = by_date.get(iso)
    if regime is None:
        return {"regime": "unknown", "freshness": "UNKNOWN",
                "regime_date": None}
    freshness = "CURRENT"
    if latest_verified_date is not None:
        lv = _day(latest_verified_date)
        rd = _day(iso)
        if lv is not None and rd is not None:
            freshness = ("STALE" if rd < lv else
                         "CURRENT" if rd == lv else "UNKNOWN")
    return {"regime": regime, "freshness": freshness,
            "regime_date": iso}

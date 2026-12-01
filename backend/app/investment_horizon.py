"""Investment-horizon (6-24 month) research review.

Technical momentum alone never justifies an investment-horizon view:
this module requires caller-supplied, point-in-time verified fundamental
and valuation evidence. Missing or unverified inputs produce a withheld
review — never a BUY, probability or fabricated valuation.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

HORIZON = "investment"
MIN_SESSIONS, MAX_SESSIONS = 126, 504


def _verified(item, name, cutoff):
    if not isinstance(item, dict):
        return f"{name}_evidence_missing"
    if item.get("status") != "verified":
        return f"{name}_not_verified"
    source_ids = item.get("source_ids", [item.get("source_id")])
    if not isinstance(source_ids, list) or not source_ids or any(
            not isinstance(x, str) or not x.strip() for x in source_ids):
        return f"{name}_source_ids_missing"
    coverage = item.get("coverage")
    try:
        coverage = Decimal(str(coverage))
    except Exception:
        return f"{name}_coverage_invalid"
    if coverage <= 0 or coverage > 1:
        return f"{name}_coverage_out_of_range"
    try:
        available = datetime.fromisoformat(
            str(item.get("available_at")).replace("Z", "+00:00"))
        if available.tzinfo is None or available.utcoffset() is None:
            return f"{name}_available_at_not_timezone_aware"
        if available > cutoff:
            return f"{name}_not_available_as_of_cutoff"
    except (TypeError, ValueError):
        return f"{name}_available_at_invalid"
    return None


def generate_investment_review(snapshot: dict, *, as_of_date: str,
                               as_of_timestamp: str) -> dict:
    """Build an investment-horizon review from verified fundamentals.

    Required verified evidence: ``fundamentals`` (earnings quality,
    balance-sheet, governance evidence) and ``valuation`` (multiples vs
    history/peers). ``technical`` momentum may corroborate but is never
    sufficient. Output is always research-only.
    """
    base = {"symbol": None, "horizon": HORIZON,
            "session_band": [MIN_SESSIONS, MAX_SESSIONS],
            "action": "NO_TRADE", "status": "withheld",
            "research_only": True, "production_eligible": False,
            "probability": None,
            "policy": "INVESTMENT_REQUIRES_FUNDAMENTAL_AND_VALUATION_EVIDENCE"}
    if not isinstance(snapshot, dict):
        return {**base, "reasons": ["snapshot_required"]}
    try:
        cutoff_date = date.fromisoformat(str(as_of_date))
        cutoff = datetime.fromisoformat(
            str(as_of_timestamp).replace("Z", "+00:00"))
        if cutoff.tzinfo is None or cutoff.utcoffset() is None:
            raise ValueError
    except (TypeError, ValueError):
        return {**base, "reasons": ["invalid_as_of"]}
    symbol = snapshot.get("symbol")
    base["symbol"] = symbol if isinstance(symbol, str) else None

    reasons = []
    for name in ("fundamentals", "valuation"):
        error = _verified(snapshot.get(name), name, cutoff)
        if error:
            reasons.append(error)
    if snapshot.get("as_of_date") and str(snapshot["as_of_date"]) > str(cutoff_date):
        reasons.append("snapshot_after_cutoff")
    if reasons:
        return {**base, "reasons": sorted(set(reasons)),
                "note": "Investment horizon withheld: fundamental and "
                        "valuation evidence is mandatory; technical "
                        "momentum alone is insufficient."}

    return {
        **base,
        "status": "review_candidate",
        "action": "RESEARCH_REVIEW_ONLY",
        "reasons": ["fundamental_and_valuation_evidence_verified",
                    "independent_horizon_eligibility_satisfied"],
        "coverage": {
            "fundamentals": snapshot["fundamentals"].get("coverage"),
            "valuation": snapshot["valuation"].get("coverage"),
        },
        "limitations": [
            "Descriptive review only — no BUY rating, target price or "
            "position size is produced without an authorized valuation "
            "model",
            "Evidence verification is caller-attested upstream; this "
            "module does not re-attest source authenticity",
            "No backtest or calibrated probability is implied",
        ],
    }

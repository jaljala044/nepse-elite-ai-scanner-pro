"""Investment-horizon (6-24 month) research review.

Technical momentum alone never justifies an investment-horizon view:
this module requires caller-supplied, point-in-time verified fundamental
and valuation evidence validated against the fundamental_evidence
contract (metrics, reporting period, publication timestamp, provenance).
Missing or unverified inputs produce a withheld review — never a BUY,
probability or fabricated valuation.
"""
from __future__ import annotations

from datetime import date, datetime, timezone, timedelta
import re

from .fundamental_evidence import (_aware, fundamental_dependencies_status,
                                   validate_fundamental_item)
from .research_trust import stamp_mapping

HORIZON = "investment"
MIN_SESSIONS, MAX_SESSIONS = 126, 504


def generate_investment_review(snapshot: dict, *, as_of_date: str,
                               as_of_timestamp: str) -> dict:
    """Build an investment-horizon review from verified fundamentals.

    Required verified evidence: ``fundamentals`` (earnings quality,
    balance-sheet, governance evidence) and ``valuation`` (multiples vs
    history/peers), each satisfying ``validate_fundamental_item``.
    ``technical`` momentum may corroborate but is never sufficient.
    Output is always research-only.
    """
    base = {"symbol": None, "horizon": HORIZON,
            "session_band": [MIN_SESSIONS, MAX_SESSIONS],
            "action": "NO_TRADE", "status": "withheld",
            "research_only": True, "production_eligible": False,
            "actionable": False, "probability": None,
            "policy": "INVESTMENT_REQUIRES_FUNDAMENTAL_AND_VALUATION_EVIDENCE"}
    if not isinstance(snapshot, dict):
        return {**base, "reasons": ["snapshot_required"]}
    try:
        cutoff_date = date.fromisoformat(str(as_of_date))
        cutoff = _aware(as_of_timestamp)
        if cutoff is None or cutoff > datetime.now(timezone.utc):
            raise ValueError
        if cutoff.astimezone(timezone(timedelta(hours=5, minutes=45))).date() != cutoff_date:
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        return {**base, "reasons": ["invalid_as_of"]}
    symbol = snapshot.get("symbol")
    base["symbol"] = symbol if isinstance(symbol, str) else None

    stamped = stamp_mapping({k: v for k, v in snapshot.items()
                             if k in ("fundamentals", "valuation",
                                      "technical")})
    reasons = []
    if not isinstance(symbol, str) or not re.fullmatch(r"[A-Z0-9]{1,20}", symbol):
        reasons.append("invalid_snapshot_symbol")
    for name in ("fundamentals", "valuation"):
        item = stamped.get(name)
        reasons.extend(validate_fundamental_item(item, kind=name, cutoff=cutoff))
        if isinstance(item, dict) and item.get("symbol") != symbol:
            reasons.append(f"{name}_symbol_mismatch")
        if isinstance(item, dict) and "horizon" in item and item["horizon"] != HORIZON:
            reasons.append(f"{name}_horizon_mismatch")
    if "as_of_date" in snapshot:
        try:
            if date.fromisoformat(snapshot["as_of_date"]) > cutoff_date:
                reasons.append("snapshot_after_cutoff")
        except (TypeError, ValueError):
            reasons.append("snapshot_date_invalid")
    deps = fundamental_dependencies_status(snapshot)
    if reasons:
        return {**base, "reasons": sorted(set(reasons)),
                "dependencies": deps,
                "note": "Investment horizon withheld: fundamental and "
                        "valuation evidence is mandatory; technical "
                        "momentum alone is insufficient."}

    return {
        **base,
        "status": "review_candidate",
        "action": "NO_TRADE",
        "reasons": ["fundamental_and_valuation_claims_schema_valid",
                    "trusted_investment_qualification_unavailable"],
        "coverage": {
            "fundamentals": snapshot["fundamentals"].get("coverage"),
            "valuation": snapshot["valuation"].get("coverage"),
        },
        "reporting_periods": {
            "fundamentals": snapshot["fundamentals"].get("reporting_period"),
            "valuation": snapshot["valuation"].get("reporting_period"),
        },
        "trust_summary": {
            "fundamentals_trust_tier":
                stamped["fundamentals"].get("trust_tier"),
            "valuation_trust_tier":
                stamped["valuation"].get("trust_tier"),
            "caller_attested_cannot_establish_trusted_eligibility": True,
        },
        "dependencies": deps,
        "limitations": [
            "Descriptive review only — no BUY rating, target price or "
            "position size is produced without an authorized valuation "
            "model",
            "Evidence verification is caller-attested upstream unless "
            "items carry an authenticated trust tier; this module does "
            "not re-attest source authenticity",
            "No backtest or calibrated probability is implied",
        ],
    }

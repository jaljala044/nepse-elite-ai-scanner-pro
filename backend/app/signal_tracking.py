"""Deterministic research signal records; storage and outcome linking are separate."""
import hashlib
import json
from datetime import datetime

HORIZONS={"t_plus_2","swing","positional","investment"}
ACTIONS={"BUY","SELL","HOLD","NO TRADE"}

def _timestamp(value):
    dt=datetime.fromisoformat(value.replace("Z","+00:00"))
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("timezone-aware timestamp required")
    return dt

def freeze_signal(*,symbol,decision_time,horizon,action,methodology,evidence,details):
    cutoff=_timestamp(decision_time)
    if not symbol or not methodology or horizon not in HORIZONS or action not in ACTIONS:
        raise ValueError("invalid signal identity")
    if action!="NO TRADE":
        raise ValueError("production recommendations are not authorized")
    if not isinstance(evidence,list) or not isinstance(details,dict):
        raise ValueError("invalid evidence or details")
    for item in evidence:
        if not item.get("evidence_id") or _timestamp(item["available_at"])>cutoff:
            raise ValueError("missing or future evidence")
    payload={"schema_version":1,"symbol":symbol,"decision_time":cutoff.isoformat(),
             "horizon":horizon,"action":action,"methodology":methodology,
             "evidence":evidence,"details":details,"classification":"research_only"}
    encoded=json.dumps(payload,sort_keys=True,separators=(",",":"),allow_nan=False)
    return {"signal_id":hashlib.sha256(encoded.encode()).hexdigest(),"record":json.loads(encoded)}

def verify_signal(envelope):
    try:
        encoded=json.dumps(envelope["record"],sort_keys=True,separators=(",",":"),allow_nan=False)
        return hashlib.sha256(encoded.encode()).hexdigest()==envelope["signal_id"]
    except (KeyError,TypeError,ValueError):
        return False


# T15 — required detail fields for Level-5 qualified signal records.
# Optional fields may be absent only when genuinely unavailable;
# they must then be reported as missing, never defaulted.
SIGNAL_DETAIL_FIELDS = {
    "security_identity": "isin_or_verified_symbol_id",
    "market_regime": "regime_label_or_unknown",
    "dataset_generation": "release_generation_id",
    "methodology_version": "scoring_methodology_version",
    "score_components": "per_feature_contributions",
    "evidence_coverage": "coverage_fraction_or_status",
    "entry": "verified_entry_price_or_zone",
    "stop": "verified_stop_price",
    "targets": "verified_target_prices",
    "position_sizing": "sized_quantity_or_withheld_reason",
    "evidence_hashes": "sha256_of_supporting_evidence",
    "confidence": "confidence_label_or_unscored",
    "invalidation": "conditions_that_void_the_signal",
}
OUTCOME_FIELDS = {
    "simulated_execution": "fill_prices_quantities_or_unfilled",
    "transaction_costs": "fees_slippage_applied",
    "outcome": "target_hit|stop_hit|expired|missed|early|late",
    "exit_date": "verified_exit_session",
}


def validate_signal_details(details, *, level5=False):
    """Report which T15 detail fields are present/missing.

    Never mutates the record; missing fields are listed so callers
    can surface them explicitly rather than defaulting silently.
    """
    if not isinstance(details, dict):
        return {"valid": False, "missing": sorted(SIGNAL_DETAIL_FIELDS),
                "reason": "details_not_a_dict"}
    missing = [k for k in SIGNAL_DETAIL_FIELDS if k not in details]
    return {"valid": not missing, "missing": missing,
            "present": sorted(SIGNAL_DETAIL_FIELDS.keys() - set(missing))}


def validate_outcome_record(outcome):
    """Same contract for outcome records appended via store_outcome."""
    if not isinstance(outcome, dict):
        return {"valid": False,
                "missing": sorted(OUTCOME_FIELDS),
                "reason": "outcome_not_a_dict"}
    missing = [k for k in OUTCOME_FIELDS if k not in outcome]
    return {"valid": not missing, "missing": missing,
            "present": sorted(OUTCOME_FIELDS.keys() - set(missing))}

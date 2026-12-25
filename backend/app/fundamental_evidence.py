"""Fundamental and valuation evidence validation (T07).

Defines the consumer contract that fundamental/valuation evidence
producers must satisfy before their output can support investment-horizon
analysis. An item is sufficient only when it carries verified status,
source provenance, a reporting period, a publication timestamp at or
before the evaluation cutoff, non-empty numeric metrics and, for
valuation, at least one recognized valuation multiple. Empty metadata
containers are never sufficient. No records are fabricated here; when
producers are absent the dependency is reported as missing.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

VALUATION_METRICS = {
    "pe_ratio", "pb_ratio", "ps_ratio", "ev_ebitda", "dividend_yield",
    "earnings_yield", "fcf_yield", "peg_ratio",
}
_PERIOD_RE = re.compile(r"^(FY|H[12]|Q[1-4]|CY)?\s?\d{4}([-/]\d{2})?$")


def _numeric(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return False
    return number.is_finite()


def _aware(value: Any):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    try:
        return parsed.astimezone(timezone.utc)
    except (OverflowError, ValueError):
        return None


def validate_fundamental_item(item: Any, *, kind: str,
                              cutoff: datetime) -> list[str]:
    """Return a list of failure reasons; empty means sufficient.

    ``kind`` is ``fundamentals`` or ``valuation``. ``cutoff`` is the
    timezone-aware evaluation timestamp.
    """
    reasons: list[str] = []
    if kind not in ("fundamentals", "valuation"):
        return ["unsupported_fundamental_kind"]
    cutoff = _aware(cutoff)
    if cutoff is None:
        return ["invalid_fundamental_cutoff"]
    if not isinstance(item, dict):
        return [f"{kind}_evidence_missing"]
    if item.get("status") != "verified":
        reasons.append(f"{kind}_not_verified")
    source_ids = item.get("source_ids", [item.get("source_id")])
    if not isinstance(source_ids, list) or not source_ids or any(
            not isinstance(x, str) or not x.strip() for x in source_ids):
        reasons.append(f"{kind}_source_ids_missing")
    coverage = item.get("coverage")
    try:
        cov = Decimal(str(coverage))
        if not cov.is_finite() or cov <= 0 or cov > 1:
            reasons.append(f"{kind}_coverage_out_of_range")
    except (InvalidOperation, TypeError, ValueError):
        reasons.append(f"{kind}_coverage_invalid")

    # Reporting period must be explicit and parseable.
    period = item.get("reporting_period")
    if not isinstance(period, str) or not _PERIOD_RE.fullmatch(period.strip()):
        reasons.append(f"{kind}_reporting_period_missing_or_invalid")

    # Publication must be timezone-aware and not after the cutoff.
    # Point-in-time evidence needs the source publication time, the time
    # it became available from that source, and capture time for this exact
    # payload. A fetch timestamp is not a substitute for either source time.
    required_timestamps = ("published_at", "available_at", "fetched_at")
    missing_timestamps = [key for key in required_timestamps if key not in item]
    if missing_timestamps:
        reasons.append(f"{kind}_required_timestamps_missing")
    else:
        parsed = {key: _aware(item[key]) for key in required_timestamps}
        if any(value is None for value in parsed.values()):
            reasons.append(f"{kind}_publication_timestamp_invalid")
        else:
            published, available, fetched = (
                parsed["published_at"], parsed["available_at"], parsed["fetched_at"]
            )
            if available < published or fetched < available:
                reasons.append(f"{kind}_availability_timeline_invalid")
            if max(parsed.values()) > cutoff:
                reasons.append(f"{kind}_published_after_cutoff")

    # Metrics must be a non-empty mapping containing at least one finite
    # numeric value — an empty container is not evidence.
    metrics = item.get("metrics")
    if not isinstance(metrics, dict) or not metrics:
        reasons.append(f"{kind}_metrics_missing_or_empty")
    else:
        numeric_values = [v for v in metrics.values() if _numeric(v)]
        if not numeric_values:
            reasons.append(f"{kind}_metrics_contain_no_numeric_values")
        if kind == "valuation":
            present = {k.strip().lower() for k, v in metrics.items()
                       if isinstance(k, str) and _numeric(v)}
            if not present & VALUATION_METRICS:
                reasons.append("valuation_metrics_missing_recognized_multiple")

    # Provenance: a content hash or source payload reference is required.
    digests = [item[key] for key in ("source_payload_sha256", "payload_sha256", "content_sha256")
               if key in item]
    if not digests or any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
                          for value in digests) or len(set(digests)) != 1:
        reasons.append(f"{kind}_payload_provenance_missing")

    return reasons


def fundamental_dependencies_status(snapshot: dict) -> dict:
    """Report which fundamental-data dependencies are absent — never
    fabricates records; used to surface missing producer integrations."""
    missing = []
    for key, label in (("fundamentals", "fundamental_statements"),
                       ("valuation", "valuation_inputs")):
        item = snapshot.get(key) if isinstance(snapshot, dict) else None
        if not isinstance(item, dict) or not item:
            missing.append({"dependency": label,
                            "status": "producer_not_connected",
                            "required_contract":
                                "verified item with source_ids, coverage, "
                                "reporting_period, available_at <= cutoff, "
                                "non-empty numeric metrics" + (
                                    ", recognized valuation multiple"
                                    if key == "valuation" else "")})
    return {"missing_dependencies": missing,
            "all_dependencies_present": not missing,
            "note": "Missing dependencies withhold investment-horizon "
                    "analysis; they are never fabricated."}

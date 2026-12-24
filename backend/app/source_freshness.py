"""Fail-closed validation of provider-supplied observation provenance.

The calculation clock is never substituted for provider observation time.
Rows imported from plain OHLCV CSVs have no source timestamp and therefore
remain UNKNOWN until a collector supplies the complete provenance envelope.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Mapping

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _aware_timestamp(value: object, field: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field}_missing")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"{field}_invalid") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field}_timezone_required")
    return parsed.astimezone(timezone.utc)


def source_freshness(
    row: Mapping,
    *,
    calculated_at: datetime,
    max_age_seconds: int = 900,
    allowed_future_skew_seconds: int = 60,
) -> dict:
    """Validate source observation time separately from fetch/calculation time.

    A complete envelope requires source_id, source_observed_at, fetched_at and
    payload_sha256. Missing metadata is UNKNOWN; malformed metadata is INVALID.
    calculated_at is used only for age calculation and is never returned as
    an observation timestamp.
    """
    if not isinstance(row, Mapping):
        return {"status": "UNKNOWN", "reason": "source_row_unavailable"}
    if max_age_seconds < 0 or allowed_future_skew_seconds < 0:
        raise ValueError("freshness_thresholds_must_be_non_negative")
    if (
        not isinstance(calculated_at, datetime)
        or calculated_at.tzinfo is None
        or calculated_at.utcoffset() is None
    ):
        raise ValueError("calculated_at_must_be_timezone_aware")

    required = ("source_id", "source_observed_at", "fetched_at", "payload_sha256")
    if any(row.get(key) in (None, "") for key in required):
        return {
            "status": "UNKNOWN",
            "reason": "source_observation_provenance_missing",
        }

    source_id, digest = row.get("source_id"), row.get("payload_sha256")
    if not isinstance(source_id, str) or not source_id.strip():
        return {"status": "INVALID", "reason": "source_id_invalid"}
    if not isinstance(digest, str) or not _SHA256.fullmatch(digest.lower()):
        return {"status": "INVALID", "reason": "payload_sha256_invalid"}

    try:
        observed = _aware_timestamp(row.get("source_observed_at"), "source_observed_at")
        fetched = _aware_timestamp(row.get("fetched_at"), "fetched_at")
    except ValueError as exc:
        return {"status": "INVALID", "reason": str(exc)}

    calculated = calculated_at.astimezone(timezone.utc)
    future_limit = calculated + timedelta(seconds=allowed_future_skew_seconds)
    if observed > fetched:
        return {"status": "INVALID", "reason": "source_observation_after_fetch"}
    if fetched > future_limit:
        return {"status": "INVALID", "reason": "fetch_after_calculation"}
    age = int((calculated - observed).total_seconds())
    if age < -allowed_future_skew_seconds:
        return {"status": "INVALID", "reason": "source_observation_in_future"}

    return {
        "status": "STALE" if age > max_age_seconds else "FRESH",
        "source_id": source_id.strip(),
        "source_observed_at_utc": observed.isoformat().replace("+00:00", "Z"),
        "fetched_at_utc": fetched.isoformat().replace("+00:00", "Z"),
        "calculated_at_utc": calculated.isoformat().replace("+00:00", "Z"),
        "payload_sha256": digest.lower(),
        "age_seconds": max(0, age),
        "max_age_seconds": max_age_seconds,
        "calculated_at_is_observation_time": False,
    }
}

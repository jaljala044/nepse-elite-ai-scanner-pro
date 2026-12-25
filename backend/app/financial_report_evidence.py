"""Financial-report evidence ingestion contract (T04–T07 consumer side).

Validates acquired company financial-report artifacts before they can
become fundamentals/valuation evidence. Acquisition itself is performed
by permitted-source producers; this module never fabricates reports — it
only admits artifacts that carry verifiable provenance: an allowed
secure source URL, a SHA-256 payload digest, a fetch timestamp, a reporting
period and extracted numeric metrics. The emitted item must still pass
``validate_fundamental_item`` before use.
"""
from __future__ import annotations

import re
from hashlib import sha256
from typing import Any
from urllib.parse import urlparse

from .fundamental_evidence import _aware, validate_fundamental_item

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def artifact_provenance_errors(artifact: Any) -> list[str]:
    """Validate the acquisition envelope of a financial-report artifact."""
    errors: list[str] = []
    if not isinstance(artifact, dict):
        return ["artifact_missing"]
    url = artifact.get("source_url") or artifact.get("url")
    try:
        parsed = urlparse(url) if isinstance(url, str) else None
        host = parsed.hostname if parsed and parsed.scheme == "https" and not parsed.username and not parsed.password else ""
    except (ValueError, TypeError):
        host = ""
    if not host:
        errors.append("source_url_invalid")
    digests = [artifact[key] for key in ("sha256", "payload_sha256") if key in artifact]
    digest = artifact.get("sha256") or artifact.get("payload_sha256")
    if not digests or any(not isinstance(v, str) or not _SHA256_RE.fullmatch(v) for v in digests):
        errors.append("payload_sha256_invalid")
    elif len(set(digests)) != 1:
        errors.append("payload_sha256_conflict")
    payload = artifact.get("payload_bytes", artifact.get("content"))
    if isinstance(payload, str):
        try:
            payload = payload.encode("utf-8")
        except UnicodeError:
            payload = None
    if not isinstance(payload, bytes) or not payload:
        errors.append("payload_bytes_missing_or_invalid")
    elif isinstance(digest, str) and sha256(payload).hexdigest() != digest:
        errors.append("payload_sha256_mismatch")
    required_timestamps = ("published_at", "available_at", "fetched_at")
    missing_timestamps = [key for key in required_timestamps if key not in artifact]
    if missing_timestamps:
        errors.append("acquisition_timestamp_missing")
    parsed_timestamps = {
        key: _aware(artifact[key])
        for key in required_timestamps if key in artifact
    }
    if any(value is None for value in parsed_timestamps.values()):
        errors.append("acquisition_timestamp_invalid")
    if not missing_timestamps and all(value is not None for value in parsed_timestamps.values()):
        published = parsed_timestamps["published_at"]
        available = parsed_timestamps["available_at"]
        fetched = parsed_timestamps["fetched_at"]
        if available < published:
            errors.append("availability_before_publication")
        if fetched < available:
            errors.append("fetched_before_availability")
    if not artifact.get("reporting_period"):
        errors.append("reporting_period_missing")
    if not isinstance(artifact.get("metrics"), dict) or \
            not artifact["metrics"]:
        errors.append("metrics_missing_or_empty")
    return errors


def build_fundamental_item(artifact: dict, *, kind: str,
                           symbol: str | None = None,
                           cutoff=None) -> tuple[dict | None, list[str]]:
    """Convert a validated artifact into a fundamentals/valuation item.

    Returns (item, errors). The item is only returned when provenance is
    valid and, when ``cutoff`` is supplied, it passes the full
    ``validate_fundamental_item`` contract.
    """
    if kind not in ("fundamentals", "valuation"):
        return None, ["unsupported_fundamental_kind"]
    errors = artifact_provenance_errors(artifact)
    if errors:
        return None, errors
    item = {
        "status": "verified",
        # A caller boolean is not proof of a verified producer manifest.
        "trust_tier": "caller_attested",
        "symbol": symbol,
        "source_ids": [artifact.get("source_id") or
                       str(artifact.get("source_url") or artifact.get("url"))],
        "coverage": artifact.get("coverage", "1.0"),
        "reporting_period": artifact["reporting_period"],
        # Preserve the source's explicit availability timestamp. Never infer
        # it from fetch time or the document's publication timestamp.
        "available_at": _aware(artifact["available_at"]).isoformat(),
        **{key: artifact[key] for key in ("fetched_at", "published_at") if key in artifact},
        "source_payload_sha256": artifact.get("sha256") or
                                artifact.get("payload_sha256"),
        "metrics": dict(artifact["metrics"]),
        "provenance": {
            "source_url": artifact.get("source_url") or artifact.get("url"),
            "fetched_at": artifact.get("fetched_at"),
            "acquisition": "external_producer_artifact",
        },
    }
    if cutoff is not None:
        contract_errors = validate_fundamental_item(
            item, kind=kind, cutoff=cutoff)
        if contract_errors:
            return None, contract_errors
    return item, []

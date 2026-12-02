"""Financial-report evidence ingestion contract (T04–T07 consumer side).

Validates acquired company financial-report artifacts before they can
become fundamentals/valuation evidence. Acquisition itself is performed
by permitted-source producers; this module never fabricates reports — it
only admits artifacts that carry verifiable provenance: an allowed
source host, a SHA-256 payload digest, a fetch timestamp, a reporting
period and extracted numeric metrics. The emitted item must still pass
``validate_fundamental_item`` before use.
"""
from __future__ import annotations

import re
from hashlib import sha256
from typing import Any
from urllib.parse import urlparse

from .fundamental_evidence import validate_fundamental_item

# Permitted official/regulatory hosts for financial reports.
ALLOWED_HOSTS = {
    "sebon.gov.np", "www.sebon.gov.np",
    "nepse.com.np", "www.nepse.com.np",
    "mof.gov.np", "www.mof.gov.np",
    # Financial-information republishers are permitted acquisition
    # sources; their artifacts remain caller_attested unless a verified
    # producer manifest upgrades them.
    "sharesansar.com", "www.sharesansar.com",
}
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def artifact_provenance_errors(artifact: Any) -> list[str]:
    """Validate the acquisition envelope of a financial-report artifact."""
    errors: list[str] = []
    if not isinstance(artifact, dict):
        return ["artifact_missing"]
    url = artifact.get("source_url") or artifact.get("url")
    try:
        host = urlparse(str(url)).hostname or ""
    except Exception:
        host = ""
    if host.lower() not in ALLOWED_HOSTS:
        errors.append("source_host_not_permitted")
    digest = artifact.get("sha256") or artifact.get("payload_sha256")
    if not isinstance(digest, str) or not _SHA256_RE.match(digest):
        errors.append("payload_sha256_invalid")
    payload = artifact.get("payload_bytes") or artifact.get("content")
    if payload is not None:
        if isinstance(payload, str):
            payload = payload.encode()
        actual = sha256(payload).hexdigest()
        if isinstance(digest, str) and actual != digest:
            errors.append("payload_sha256_mismatch")
    for field in ("fetched_at", "available_at", "published_at"):
        if artifact.get(field):
            break
    else:
        errors.append("acquisition_timestamp_missing")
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
    errors = artifact_provenance_errors(artifact)
    if errors:
        return None, errors
    item = {
        "status": "verified",
        # producer_manifest tier requires a verified producer manifest;
        # unverified acquisitions stay caller_attested.
        "trust_tier": ("producer_manifest"
                       if artifact.get("manifest_verified") is True
                       else "caller_attested"),
        "symbol": symbol,
        "source_ids": [artifact.get("source_id") or
                       str(artifact.get("source_url") or artifact.get("url"))],
        "coverage": artifact.get("coverage", "1.0"),
        "reporting_period": artifact["reporting_period"],
        "available_at": artifact.get("fetched_at") or
                        artifact.get("available_at") or
                        artifact.get("published_at"),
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
            item, kind=kind if kind in ("fundamentals", "valuation")
            else "fundamentals", cutoff=cutoff)
        if contract_errors:
            return None, contract_errors
    return item, []

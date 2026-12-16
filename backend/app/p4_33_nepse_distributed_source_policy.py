"""Step 98: fail-closed provider metadata for NEPSE-derived research sources.

A provider label alone does not prove publisher identity, canonical host,
upstream lineage, permitted use or independence. Unreviewed sources remain
explicitly unverified research evidence.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

_PROVIDER_NAMES = {
    "sharehub": "ShareHub Nepal",
    "chukul": "Chukul",
    "sharesansar": "ShareSansar",
    "punji": "Punji",
    "merolagani": "Merolagani",
    "nepsealpha": "NepseAlpha",
    "chartnepali": "ChartNepali",
    "bullhouse": "Bullhouse Investment",
}

# No canonical host or ownership lineage is asserted until a separately
# reviewed publisher registry supplies it. These entries are collection labels,
# not trusted publisher attestations.
DEFAULT_PROVIDERS = {
    provider_id: {
        "display_name": display_name,
        "publisher_id": None,
        "canonical_hosts": (),
        "product_modality": "market_data_distribution",
        "upstream_lineage": None,
        "permitted_use": "research_only",
        "evidence_tier": "unverified_distribution",
        "enabled": True,
    }
    for provider_id, display_name in _PROVIDER_NAMES.items()
}


def _verified_entry(provider: dict[str, Any] | None, source_url: str | None) -> dict[str, Any] | None:
    if not isinstance(provider, dict) or provider.get("enabled") is not True:
        return None
    if not isinstance(source_url, str) or not source_url.strip():
        return None
    try:
        parsed = urlsplit(source_url)
        host = (parsed.hostname or "").lower().rstrip(".")
        port = parsed.port
    except ValueError:
        # Malformed IPv6 literals and invalid ports are validation failures,
        # not uncaught exceptions in a research classifier.
        return None
    hosts = provider.get("canonical_hosts")
    if (parsed.scheme != "https" or not host or parsed.username is not None
            or parsed.password is not None or port not in (None, 443)
            or not isinstance(hosts, (list, tuple, set)) or host not in hosts):
        return None
    required = ("publisher_id", "upstream_lineage", "product_modality", "permitted_use", "evidence_tier")
    if any(not isinstance(provider.get(key), str) or not provider[key].strip() for key in required):
        return None
    if provider["permitted_use"] != "research_only":
        return None
    return {**provider, "canonical_host": host}


def classify_source_record(*, provider_id: str, captured_at: str, published_at: str | None,
                           raw_sha256: str, symbol: str, session_date: str,
                           fields_present: list[str], expected_fields: list[str],
                           independent_check_status: str = "pending",
                           source_url: str | None = None,
                           independent_observations: list[dict[str, Any]] | None = None,
                           provider_registry: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    normalized_id = provider_id.strip().lower() if isinstance(provider_id, str) else ""
    registry = provider_registry if provider_registry is not None else DEFAULT_PROVIDERS
    provider = registry.get(normalized_id)
    verified = _verified_entry(provider, source_url)
    provider_disabled = isinstance(provider, dict) and provider.get("enabled") is False
    errors = []
    if provider_disabled:
        # An operator's explicit disable withdraws research eligibility; it is
        # not equivalent to an unverified but otherwise usable distribution.
        errors.append("provider_disabled")
    if not normalized_id:
        errors.append("provider_id_missing")
    if not captured_at:
        errors.append("capture_timestamp_missing")
    if not isinstance(symbol, str) or not symbol.strip():
        errors.append("symbol_missing")
    if not isinstance(session_date, str) or not session_date.strip():
        errors.append("session_date_missing")
    if (not isinstance(raw_sha256, str) or len(raw_sha256) != 64
            or any(c not in "0123456789abcdef" for c in raw_sha256)):
        errors.append("raw_sha256_invalid")
    if not isinstance(fields_present, list) or not isinstance(expected_fields, list):
        errors.append("field_lists_invalid")
        missing = []
    else:
        missing = sorted(set(expected_fields) - set(fields_present))
        if missing:
            errors.append("required_fields_missing")
    if published_at and captured_at and published_at > captured_at:
        errors.append("published_after_capture")

    independent_lineages = set()
    independent_refs = []
    if verified:
        independent_lineages.add(verified["upstream_lineage"])
    for observation in independent_observations or []:
        if not isinstance(observation, dict):
            continue
        independent_id = observation.get("provider_id")
        candidate = _verified_entry(registry.get(independent_id), observation.get("source_url"))
        digest = observation.get("raw_sha256")
        evidence_ref = observation.get("evidence_ref")
        if (candidate and isinstance(digest, str) and len(digest) == 64
                and all(c in "0123456789abcdef" for c in digest)
                and isinstance(evidence_ref, str) and evidence_ref.strip()):
            independent_lineages.add(candidate["upstream_lineage"])
            independent_refs.append(evidence_ref)

    if errors:
        status = "QUARANTINED"
    elif verified is None:
        # A conflict claim cannot upgrade an unknown or wrong-host source into
        # a recognized conflict review. Keep the unverified disposition.
        status = "UNVERIFIED_RESEARCH_ONLY"
    elif independent_check_status == "conflict":
        status = "CONFLICT_REVIEW"
    elif (independent_check_status == "match"
          and len(independent_lineages) >= 2
          and bool(independent_refs)):
        status = "INDEPENDENT_MATCH_REVIEW_REQUIRED"
    else:
        status = "REGISTERED_DISTRIBUTION_PENDING_REVIEW"

    return {
        "provider_id": normalized_id,
        "provider_name": provider.get("display_name") if isinstance(provider, dict) else None,
        "claimed_publisher_id": verified.get("publisher_id") if verified else None,
        "matched_registry_host": verified.get("canonical_host") if verified else None,
        "canonical_host": verified.get("canonical_host") if verified else None,
        "claimed_product_modality": verified.get("product_modality") if verified else None,
        "claimed_upstream_lineage": verified.get("upstream_lineage") if verified else None,
        "source_lineage": "unverified",
        "upstream_lineage": None,
        "permitted_use": verified.get("permitted_use") if verified else "research_only",
        "evidence_tier": verified.get("evidence_tier") if verified else "unverified_distribution",
        # Exact host/metadata match is not itself a signed publisher attestation.
        "publisher_registry_match": verified is not None,
        "publisher_identity_verified": False,
        "status": status,
        "errors": errors,
        "missing_fields": missing,
        "independent_check_status": independent_check_status,
        "candidate_lineage_count": len(independent_lineages),
        "independent_evidence_refs": independent_refs,
        "primary_exchange_origin_independently_proven": False,
        "raw_sha256": raw_sha256,
        "source_url": source_url,
        "symbol": symbol,
        "session_date": session_date,
        "eligible_for_research": not provider_disabled and status in {
            "UNVERIFIED_RESEARCH_ONLY", "REGISTERED_DISTRIBUTION_PENDING_REVIEW",
            "INDEPENDENT_MATCH_REVIEW_REQUIRED", "CONFLICT_REVIEW",
        },
        # This helper never authorizes production admission or trade signals.
        "eligible_for_production_signal": False,
    }

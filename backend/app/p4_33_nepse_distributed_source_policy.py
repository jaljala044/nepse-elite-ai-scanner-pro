"""Step 98: fail-closed registry for NEPSE-derived distribution sources.

A provider name is not proof of publisher identity, upstream lineage, or independent
corroboration. Unknown or unverified sources remain research-only.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import urlsplit


# Only hosts evidenced by the repository's own capture/source manifest are enabled.
# Other named providers remain registered but disabled until their canonical publisher
# domain and product identity are independently reviewed.
DEFAULT_PROVIDERS: dict[str, dict[str, Any]] = {
    "sharehub": {
        "publisher_id": "sharehub-nepal",
        "display_name": "ShareHub Nepal",
        "canonical_hosts": ["sharehubnepal.com"],
        "product": "historical market-data distribution",
        "modality": "web/API distribution",
        "upstream_lineage_id": None,
        "upstream_lineage_verified": False,
        "permitted_use": ["research"],
        "evidence_tier": "unverified_secondary",
        "enabled": True,
    },
    "chukul": {
        "publisher_id": "chukul",
        "display_name": "Chukul",
        "canonical_hosts": ["chukul.com"],
        "product": "market chart distribution",
        "modality": "web chart distribution",
        "upstream_lineage_id": None,
        "upstream_lineage_verified": False,
        "permitted_use": ["research"],
        "evidence_tier": "unverified_secondary",
        "enabled": True,
    },
    "sharesansar": {
        "publisher_id": "sharesansar",
        "display_name": "ShareSansar",
        "canonical_hosts": ["sharesansar.com"],
        "product": "market data and company information",
        "modality": "web distribution",
        "upstream_lineage_id": None,
        "upstream_lineage_verified": False,
        "permitted_use": ["research"],
        "evidence_tier": "unverified_secondary",
        "enabled": True,
    },
    "punji": {
        "publisher_id": "punji-unverified",
        "display_name": "Punji",
        "canonical_hosts": [],
        "product": "unverified",
        "modality": "unverified",
        "upstream_lineage_id": None,
        "upstream_lineage_verified": False,
        "permitted_use": ["research"],
        "evidence_tier": "unverified_secondary",
        "enabled": False,
    },
    "merolagani": {
        "publisher_id": "merolagani-unverified",
        "display_name": "Merolagani",
        "canonical_hosts": [],
        "product": "unverified",
        "modality": "unverified",
        "upstream_lineage_id": None,
        "upstream_lineage_verified": False,
        "permitted_use": ["research"],
        "evidence_tier": "unverified_secondary",
        "enabled": False,
    },
    "nepsealpha": {
        "publisher_id": "nepsealpha-unverified",
        "display_name": "NepseAlpha",
        "canonical_hosts": [],
        "product": "unverified",
        "modality": "unverified",
        "upstream_lineage_id": None,
        "upstream_lineage_verified": False,
        "permitted_use": ["research"],
        "evidence_tier": "unverified_secondary",
        "enabled": False,
    },
    "chartnepali": {
        "publisher_id": "chartnepali-unverified",
        "display_name": "ChartNepali",
        "canonical_hosts": [],
        "product": "unverified",
        "modality": "unverified",
        "upstream_lineage_id": None,
        "upstream_lineage_verified": False,
        "permitted_use": ["research"],
        "evidence_tier": "unverified_secondary",
        "enabled": False,
    },
    "bullhouse": {
        "publisher_id": "bullhouse-unverified",
        "display_name": "Bullhouse Investment",
        "canonical_hosts": [],
        "product": "unverified",
        "modality": "unverified",
        "upstream_lineage_id": None,
        "upstream_lineage_verified": False,
        "permitted_use": ["research"],
        "evidence_tier": "unverified_secondary",
        "enabled": False,
    },
}


def _timestamp(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field}_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field}_must_be_timezone_aware")
    return parsed.astimezone(timezone.utc)


def _host_matches(host: str, allowed_hosts: list[str]) -> bool:
    candidate = host.rstrip(".").lower()
    return any(
        candidate == allowed.rstrip(".").lower()
        or candidate.endswith("." + allowed.rstrip(".").lower())
        for allowed in allowed_hosts
    )


def classify_source_record(
    *,
    provider_id: str,
    captured_at: str,
    published_at: str | None,
    raw_sha256: str,
    symbol: str,
    session_date: str,
    fields_present: list[str],
    expected_fields: list[str],
    source_url: str | None = None,
    independent_check_status: str = "pending",
    independent_check_provider_id: str | None = None,
    provider_registry: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    registry = provider_registry if provider_registry is not None else DEFAULT_PROVIDERS
    key = provider_id.strip().lower() if isinstance(provider_id, str) else ""
    provider = registry.get(key)
    errors: list[str] = []

    if not provider or not provider.get("enabled"):
        errors.append("provider_not_registered_or_disabled")
    if provider:
        required_metadata = (
            "publisher_id", "product", "modality", "permitted_use", "evidence_tier"
        )
        if any(not provider.get(name) for name in required_metadata):
            errors.append("provider_registry_metadata_incomplete")
        hosts = provider.get("canonical_hosts")
        if not isinstance(hosts, list) or not hosts:
            errors.append("provider_canonical_host_unverified")
        if source_url:
            try:
                parsed_url = urlsplit(source_url)
                host = parsed_url.hostname
                if parsed_url.scheme not in {"http", "https"} or not host:
                    raise ValueError
                if parsed_url.username or parsed_url.password:
                    raise ValueError
                if not isinstance(hosts, list) or not _host_matches(host, hosts):
                    errors.append("provider_host_mismatch")
            except ValueError:
                errors.append("source_url_invalid")
        else:
            errors.append("source_url_missing")

    try:
        captured = _timestamp(captured_at, "capture_timestamp")
    except ValueError as exc:
        errors.append(str(exc))
        captured = None

    published = None
    if published_at:
        try:
            published = _timestamp(published_at, "published_timestamp")
        except ValueError as exc:
            errors.append(str(exc))
        if published and captured and published > captured:
            errors.append("published_after_capture")

    if not isinstance(symbol, str) or not symbol.strip():
        errors.append("symbol_missing")
    try:
        if not isinstance(session_date, str) or date.fromisoformat(session_date).isoformat() != session_date:
            raise ValueError
    except (TypeError, ValueError):
        errors.append("session_date_invalid")

    digest = raw_sha256.lower() if isinstance(raw_sha256, str) else ""
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        errors.append("raw_sha256_invalid")

    missing = sorted(set(expected_fields) - set(fields_present))
    if missing:
        errors.append("required_fields_missing")

    independent_provider = None
    if independent_check_provider_id:
        independent_provider = registry.get(independent_check_provider_id.strip().lower())

    lineage_verified = bool(
        provider
        and independent_provider
        and provider.get("upstream_lineage_verified") is True
        and independent_provider.get("upstream_lineage_verified") is True
        and provider.get("upstream_lineage_id")
        and independent_provider.get("upstream_lineage_id")
        and provider.get("upstream_lineage_id") != independent_provider.get("upstream_lineage_id")
    )
    if independent_check_status == "match" and not lineage_verified:
        errors.append("independent_lineage_not_verified")

    if errors:
        status = "QUARANTINED"
    elif independent_check_status == "match" and lineage_verified:
        status = "CORROBORATED"
    elif independent_check_status == "conflict":
        status = "CONFLICT_REVIEW"
    else:
        status = "TRUSTED_DISTRIBUTION_PENDING_CROSSCHECK"

    permitted = provider.get("permitted_use", []) if provider else []
    return {
        "provider_id": key,
        "publisher_id": provider.get("publisher_id") if provider else None,
        "provider_name": provider.get("display_name") if provider else None,
        "product": provider.get("product") if provider else None,
        "modality": provider.get("modality") if provider else None,
        "canonical_hosts": provider.get("canonical_hosts", []) if provider else [],
        "source_lineage": provider.get("upstream_lineage_id") if provider else None,
        "upstream_lineage_verified": bool(provider and provider.get("upstream_lineage_verified")),
        "permitted_use": permitted,
        "evidence_tier": provider.get("evidence_tier") if provider else "unknown",
        "status": status,
        "errors": errors,
        "missing_fields": missing,
        "independent_check_status": independent_check_status,
        "independent_check_provider_id": independent_check_provider_id,
        "primary_exchange_origin_independently_proven": False,
        "raw_sha256": digest,
        "symbol": symbol.strip().upper() if isinstance(symbol, str) else None,
        "session_date": session_date,
        "eligible_for_research": status in {
            "CORROBORATED", "TRUSTED_DISTRIBUTION_PENDING_CROSSCHECK"
        } and "research" in permitted,
        "eligible_for_production_signal": (
            status == "CORROBORATED"
            and "production" in permitted
            and provider is not None
            and provider.get("evidence_tier") == "primary_exchange_verified"
        ),
    }

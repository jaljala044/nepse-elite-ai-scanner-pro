"""Fail-closed metadata contract for generation-bound historical reads.

This module validates metadata only. It deliberately does not load market data,
grant provider rights, admit records, or connect to the legacy OHLCV tables.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping


_SHA256 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class HistoricalGeneration:
    generation_id: str
    release_id: str
    source_id: str
    source_observed_at_utc: datetime
    decision_cutoff_utc: datetime
    generated_at_utc: datetime
    artifact_sha256: str
    rights_evidence_sha256: str
    source_lineage: tuple[str, ...]


def _utc_timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} is required as an ISO-8601 UTC timestamp")
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"{field} must be a valid ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include an explicit UTC offset")
    if parsed.utcoffset().total_seconds() != 0:
        raise ValueError(f"{field} must be UTC")
    return parsed.astimezone(timezone.utc)


def _required_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} is required")
    return value.strip()


def _sha256(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise ValueError(f"{field} must be a lowercase SHA-256 digest")
    return value


def validate_generation_manifest(payload: Mapping[str, Any]) -> HistoricalGeneration:
    """Validate a provider-qualified, immutable generation descriptor.

    Provider rights are an externally verified prerequisite. A manifest can
    only claim qualification when it carries a pinned rights-evidence digest;
    this function validates the declaration's shape, not its legal truth.
    """
    if not isinstance(payload, Mapping):
        raise ValueError("generation manifest must be an object")

    rights_status = _required_text(payload.get("provider_rights_status"), "provider_rights_status")
    if rights_status != "qualified":
        raise ValueError("provider reuse/retention rights are not qualified")

    lineage = payload.get("source_lineage")
    if not isinstance(lineage, (list, tuple)) or not lineage:
        raise ValueError("source_lineage must contain at least one source identity")
    normalized_lineage = tuple(_required_text(item, "source_lineage item") for item in lineage)
    if len(set(normalized_lineage)) != len(normalized_lineage):
        raise ValueError("source_lineage identities must be unique")

    observed = _utc_timestamp(payload.get("source_observed_at_utc"), "source_observed_at_utc")
    cutoff = _utc_timestamp(payload.get("decision_cutoff_utc"), "decision_cutoff_utc")
    generated = _utc_timestamp(payload.get("generated_at_utc"), "generated_at_utc")
    if observed > cutoff:
        raise ValueError("decision_cutoff_utc cannot precede source observation")
    if generated < observed:
        raise ValueError("generated_at_utc cannot precede source observation")
    if generated < cutoff:
        raise ValueError("generated_at_utc cannot precede decision cutoff")

    return HistoricalGeneration(
        generation_id=_required_text(payload.get("generation_id"), "generation_id"),
        release_id=_required_text(payload.get("release_id"), "release_id"),
        source_id=_required_text(payload.get("source_id"), "source_id"),
        source_observed_at_utc=observed,
        decision_cutoff_utc=cutoff,
        generated_at_utc=generated,
        artifact_sha256=_sha256(payload.get("artifact_sha256"), "artifact_sha256"),
        rights_evidence_sha256=_sha256(payload.get("rights_evidence_sha256"), "rights_evidence_sha256"),
        source_lineage=normalized_lineage,
    )

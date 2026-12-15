"""Trust-tier separation for research evidence inputs (T01).

Caller-supplied dicts are always ``caller_attested`` — their internal
``status``/``verified`` labels are claims, not proof. Only records loaded
through the independently reviewed capture provider may establish stronger
trust. This legacy compatibility module does not authenticate store rows. Outputs must
never let caller-attested labels establish trusted eligibility.
"""
from __future__ import annotations

from typing import Any

TRUST_CALLER_ATTESTED = "caller_attested"
TRUST_AUTHENTICATED_STORE = "authenticated_store"
TRUST_PRODUCER_MANIFEST = "producer_manifest"
TRUSTED_TIERS = {TRUST_AUTHENTICATED_STORE, TRUST_PRODUCER_MANIFEST}


def stamp_trust(item: Any, tier: str = TRUST_CALLER_ATTESTED) -> Any:
    """Return a copy of an evidence item labelled with its trust tier.

    The trust tier is server-controlled: any caller-supplied
    ``trust_tier`` claim is overwritten. ``producer_manifest`` is reserved
    for verified producer-manifest consumers and is never assigned to
    inline caller input.
    """
    if not isinstance(item, dict):
        return item
    stamped = dict(item)
    stamped["trust_tier"] = tier
    return stamped


def stamp_mapping(evidence: dict | None) -> dict:
    """Stamp every top-level evidence item in a gate-evidence mapping."""
    if not isinstance(evidence, dict):
        return {}
    return {key: stamp_trust(value) for key, value in evidence.items()}


def resolve_record_ids(record_ids: list[str] | None,
                       database_path: str | None = None) -> tuple[dict, list[str]]:
    """Legacy lookup cannot authenticate bronze rows.

    Use the server-owned reviewed capture provider for signed evidence.
    This compatibility interface intentionally denies all store promotion.
    """
    if not record_ids:
        return {}, []
    if not isinstance(record_ids, list) or any(
            not isinstance(rid, str) or not rid.strip() for rid in record_ids):
        return {}, ["evidence_record_ids_must_be_nonblank_strings"]
    return {}, [f"{rid}: reviewed_capture_required" for rid in record_ids]


def merge_evidence(inline: dict | None,
                   record_ids: list[str] | None = None,
                   database_path: str | None = None,
                   record_key_prefix: str = "store:") -> tuple[dict, dict]:
    """Merge caller-attested inline evidence; legacy store promotion is disabled.

    Legacy store selectors report that signed review is required. Returns (merged_evidence, resolution_report).
    """
    merged = stamp_mapping(inline)
    report = {"caller_attested_keys": sorted(merged),
              "authenticated_records": [], "errors": []}
    if record_ids:
        store_items, errors = resolve_record_ids(record_ids, database_path)
        report["errors"] = errors
        for record_id, item in store_items.items():
            key = f"{record_key_prefix}{record_id}"
            merged[key] = item
            report["authenticated_records"].append(record_id)
    return merged, report

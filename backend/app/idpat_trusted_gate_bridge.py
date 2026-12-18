"""Bridge deployment-pinned trusted artifacts into IDPAT's seven gates.

The deployment registry and payload root are server-owned. No request body is
used to attest a gate. Missing or rejected artifacts block their dependent gate.
"""
from __future__ import annotations

from datetime import datetime
from typing import Mapping

from .idpat_source_evidence import GATE_REQUIREMENTS, derive_idpat_gate_evidence
from .trusted_artifact_store import TrustedArtifactStore

GATE_ARTIFACTS = {
    "market": ("market_health", "index_intelligence"),
    "sector": ("sector_rotation",),
    "broker": ("broker_profiles", "broker_sector_rotation"),
    "liquidity": ("ohlcv_quality", "turnover_quality"),
    "execution": ("execution_readiness",),
    "corporate_actions": ("corporate_actions",),
    "source_quality": ("source_quality",),
}
REQUIRED_ARTIFACTS = tuple(dict.fromkeys(
    name for names in GATE_ARTIFACTS.values() for name in names
))


# Preserve the source-specific contract of the original adapter: one pinned
# module cannot supply another module's prerequisite.
FIELD_OWNERS = {
    "index_integrity_status": "index_intelligence",
    "calendar_status": "market_health",
    "market_summary_finality_verified": "market_health",
    "reconciliation_status": "broker_profiles",
    "verified_amount_coverage": "broker_profiles",
    "identity_policy_status": "broker_sector_rotation",
    "ohlcv_integrity_status": "ohlcv_quality",
    "per_security_coverage_ratio": "ohlcv_quality",
    "turnover_status": "turnover_quality",
}

RESERVED_FIELDS = frozenset({"report_status", "source_id", "evidence_id",
                             "source_ids", "evidence_ids", "available_at"})


def _aware(value):
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("artifact_available_at_must_be_timezone_aware")
    return parsed


def derive_idpat_gates_from_trusted_store(
    store: TrustedArtifactStore, *, decision_date: str, decision_time: str
) -> dict:
    """Load server-pinned payloads and derive gate evidence without client claims."""
    if not isinstance(store, TrustedArtifactStore):
        raise TypeError("trusted_artifact_store_required")
    artifacts = store.load(
        decision_date=decision_date,
        decision_time=decision_time,
        required_modules=REQUIRED_ARTIFACTS,
        exact_payload_numbers=True,
    )
    reports, artifact_rejections, lineage = {}, {}, {}
    for gate, names in GATE_ARTIFACTS.items():
        loaded = [artifacts.get(name) for name in names]
        rejected = {}
        for name, item in zip(names, loaded):
            if not isinstance(item, dict):
                rejected[name] = "artifact_missing"
            elif item.get("status") not in {"observed", "research_only", "descriptive_only"}:
                rejected[name] = "artifact_not_admitted"
        if rejected:
            artifact_rejections[gate] = rejected
            reports[gate] = {"report_status": "blocked"}
            continue

        if len({item["session_calendar_id"] for item in loaded}) != 1:
            artifact_rejections[gate] = {"context": "session_calendar_mismatch"}
            reports[gate] = {"report_status": "blocked"}
            continue

        source_ids, evidence_ids, available = [], [], []
        payload = {}
        for name, item in zip(names, loaded):
            source_ids.extend(item["source_ids"])
            evidence_ids.extend(item["evidence_ids"])
            available.append(_aware(item["available_at"]))
            data = item.get("data")
            if not isinstance(data, Mapping):
                rejected[name] = "artifact_payload_not_object"
                break
            for key, value in data.items():
                if key == "session_calendar_id":
                    # Only the pinned registry defines the evidence calendar.
                    # A redundant payload declaration must agree exactly.
                    if value != item["session_calendar_id"]:
                        rejected[name] = "artifact_calendar_metadata_conflict"
                        break
                    continue
                if key in FIELD_OWNERS and FIELD_OWNERS[key] != name:
                    # Ignore unrelated descriptive fields, but never use a
                    # prerequisite from a different module in this gate.
                    if key in GATE_REQUIREMENTS[gate]["fields"] or key in GATE_REQUIREMENTS[gate].get("ratios", {}):
                        rejected[name] = "gate_field_wrong_source"
                        break
                    continue
                if key in RESERVED_FIELDS:
                    rejected[name] = "reserved_artifact_field"
                    break
                if key in payload and (type(payload[key]) is not type(value) or payload[key] != value):
                    rejected[name] = "conflicting_artifact_field"
                    break
                payload[key] = value
            if rejected:
                break
        if rejected:
            artifact_rejections[gate] = rejected
            reports[gate] = {"report_status": "blocked"}
            continue
        source_ids = sorted(set(source_ids))
        evidence_ids = sorted(set(evidence_ids))
        # Composite IDs are deterministic references to the contributing
        # server-pinned IDs; full individual lineage is retained alongside.
        reports[gate] = {
            "report_status": "validated",
            "source_id": "|".join(source_ids),
            "evidence_id": "|".join(evidence_ids),
            "source_ids": source_ids,
            "evidence_ids": evidence_ids,
            "available_at": max(available).isoformat(),
            **payload,
        }
        lineage[gate] = {
            "source_ids": source_ids,
            "evidence_ids": evidence_ids,
            "artifact_modules": list(names),
        }

    # Validate gate prerequisites before checking bundle-wide consistency.
    # Rejected gates do not contribute a calendar to the verified subset.
    result = derive_idpat_gate_evidence(reports, decision_time=decision_time)
    verified_gates = tuple(result["gate_evidence"])
    calendars = {artifacts[name]["session_calendar_id"]
                 for gate in verified_gates for name in GATE_ARTIFACTS[gate]}
    if len(calendars) > 1:
        for gate in verified_gates:
            reports[gate] = {"report_status": "blocked"}
            artifact_rejections.setdefault(gate, {})["context"] = "session_calendar_mismatch"
            lineage.pop(gate, None)
        result = derive_idpat_gate_evidence(reports, decision_time=decision_time)
    result["artifact_rejections"] = artifact_rejections
    result["lineage"] = lineage
    result["artifact_modules_required"] = list(REQUIRED_ARTIFACTS)
    result["trust_boundary"] = "deployment_registry_and_server_owned_artifact_root"
    result["production_enabled"] = False
    return result

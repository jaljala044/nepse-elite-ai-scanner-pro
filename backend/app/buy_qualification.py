"""Server-owned, evidence-bound BUY qualification envelopes.

This module deliberately does not score securities or trust request-body
eligibility flags. The caller must provide server-owned canonical identity,
policy and evidence-store adapters. Missing adapters/evidence fail closed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import re
from typing import Any, Callable, Mapping

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_REQUIRED_GATES = (
    "data_quality", "market_regime", "sector_strength", "trend_structure",
    "relative_strength", "volume_confirmation", "broker_trust",
    "liquidity_execution", "corporate_action", "reward_risk",
)
_ALLOWED_HORIZONS = {"t_plus_2", "swing", "positional", "investment"}
_ENVELOPE_SEAL = object()


class QualificationError(ValueError):
    """A BUY qualification request failed a security invariant."""


@dataclass(frozen=True)
class QualificationEnvelope:
    envelope_id: str
    symbol: str
    security_id: str
    horizon: str
    decision_cutoff: str
    policy_version: str
    evidence: tuple[Mapping[str, str], ...]
    gates: Mapping[str, Mapping[str, Any]]
    trusted_eligible: bool
    created_at: str
    _seal: object = field(default=None, repr=False, compare=False)


def _timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, str):
        raise QualificationError(field + "_invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise QualificationError(field + "_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise QualificationError(field + "_timezone_required")
    return parsed.astimezone(timezone.utc)


def _canonical_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def create_qualification_envelope(
    *,
    requested_symbol: str,
    requested_horizon: str,
    decision_cutoff: str,
    evidence_record_ids: list[str],
    canonical_security_lookup: Callable[[str], Mapping[str, Any] | None],
    evidence_record_lookup: Callable[[str], Mapping[str, Any] | None],
    resolve_named_gates: Callable[[str, str, str, list[Mapping[str, Any]]],
                                  Mapping[str, Mapping[str, Any]]],
    policy_version: str,
    supported_policy_versions: set[str],
    now: datetime | None = None,
    max_evidence_age: timedelta = timedelta(days=7),
) -> QualificationEnvelope:
    """Create qualification solely from canonical identity and stored evidence.

    Evidence records must include record_id, symbol, security_id, horizon,
    available_at, decision_cutoff, source_payload_sha256, payload_bytes and
    trust_tier. The SHA-256 is recomputed from exact payload bytes here.
    Gate resolver must return the complete named gate set; every gate must
    explicitly be trusted_eligible=True and eligible=True.
    """
    current = (now or datetime.now(timezone.utc))
    if current.tzinfo is None or current.utcoffset() is None:
        raise QualificationError("server_clock_timezone_required")
    current = current.astimezone(timezone.utc)
    cutoff = _timestamp(decision_cutoff, "decision_cutoff")
    if cutoff > current:
        raise QualificationError("future_decision_cutoff")
    if requested_horizon not in _ALLOWED_HORIZONS:
        raise QualificationError("unsupported_horizon")
    if not isinstance(requested_symbol, str) or not requested_symbol.strip():
        raise QualificationError("symbol_required")
    if policy_version not in supported_policy_versions:
        raise QualificationError("unknown_policy_version")
    if not isinstance(evidence_record_ids, list) or not evidence_record_ids:
        raise QualificationError("evidence_records_required")
    if len(evidence_record_ids) != len(set(evidence_record_ids)):
        raise QualificationError("duplicate_evidence_record_id")

    identity = canonical_security_lookup(requested_symbol.strip().upper())
    if not isinstance(identity, Mapping):
        raise QualificationError("canonical_security_not_found")
    symbol = identity.get("symbol")
    security_id = identity.get("security_id")
    if not isinstance(symbol, str) or not isinstance(security_id, str):
        raise QualificationError("canonical_identity_incomplete")
    if symbol != requested_symbol.strip().upper():
        raise QualificationError("canonical_symbol_mismatch")

    records: list[Mapping[str, Any]] = []
    evidence_refs: list[Mapping[str, str]] = []
    for record_id in evidence_record_ids:
        if not isinstance(record_id, str) or not record_id.strip():
            raise QualificationError("invalid_evidence_record_id")
        record = evidence_record_lookup(record_id)
        if not isinstance(record, Mapping):
            raise QualificationError("evidence_record_missing")
        if record.get("record_id") != record_id:
            raise QualificationError("evidence_record_id_mismatch")
        if record.get("symbol") != symbol:
            raise QualificationError("cross_symbol_evidence_replay")
        if str(record.get("security_id")) != security_id:
            raise QualificationError("security_id_mismatch")
        if record.get("horizon") != requested_horizon:
            raise QualificationError("cross_horizon_evidence_replay")
        if record.get("decision_cutoff") != decision_cutoff:
            raise QualificationError("evidence_cutoff_mismatch")
        available = _timestamp(record.get("available_at"), "evidence_available_at")
        if available > current:
            raise QualificationError("future_evidence")
        if available > cutoff:
            raise QualificationError("evidence_after_decision_cutoff")
        if current - available > max_evidence_age:
            raise QualificationError("stale_evidence")
        payload = record.get("payload_bytes")
        digest = record.get("source_payload_sha256")
        if not isinstance(payload, bytes) or not isinstance(digest, str) or not _SHA256.fullmatch(digest):
            raise QualificationError("evidence_payload_binding_missing")
        if sha256(payload).hexdigest() != digest:
            raise QualificationError("evidence_payload_digest_mismatch")
        if record.get("trust_tier") not in {"authenticated", "producer_manifest_verified"}:
            raise QualificationError("evidence_not_authenticated")
        records.append(record)
        evidence_refs.append({"record_id": record_id, "sha256": digest})

    gates = resolve_named_gates(symbol, security_id, requested_horizon, records)
    if not isinstance(gates, Mapping) or set(gates) != set(_REQUIRED_GATES):
        raise QualificationError("named_risk_gates_incomplete")
    for name in _REQUIRED_GATES:
        gate = gates[name]
        if not isinstance(gate, Mapping):
            raise QualificationError("risk_gate_invalid:" + name)
        if gate.get("trusted_eligible") is not True or gate.get("eligible") is not True:
            raise QualificationError("risk_gate_not_trusted_eligible:" + name)

    created = current.isoformat().replace("+00:00", "Z")
    identity_payload = {
        "symbol": symbol, "security_id": security_id,
        "horizon": requested_horizon, "decision_cutoff": decision_cutoff,
        "policy_version": policy_version, "evidence": evidence_refs,
        "gates": gates, "created_at": created,
    }
    envelope_id = sha256(_canonical_json(identity_payload)).hexdigest()
    return QualificationEnvelope(
        envelope_id=envelope_id, symbol=symbol, security_id=security_id,
        horizon=requested_horizon, decision_cutoff=decision_cutoff,
        policy_version=policy_version, evidence=tuple(evidence_refs),
        gates=dict(gates), trusted_eligible=True, created_at=created,
        _seal=_ENVELOPE_SEAL,
    )


def buy_authorized(envelope: QualificationEnvelope | None) -> bool:
    """Only a server-created, fully trusted envelope can authorize BUY."""
    return bool(
        isinstance(envelope, QualificationEnvelope)
        and envelope._seal is _ENVELOPE_SEAL
        and envelope.trusted_eligible is True
        and envelope.evidence
        and set(envelope.gates) == set(_REQUIRED_GATES)
        and all(
            isinstance(envelope.gates[name], Mapping)
            and envelope.gates[name].get("trusted_eligible") is True
            and envelope.gates[name].get("eligible") is True
            for name in _REQUIRED_GATES
        )
    )

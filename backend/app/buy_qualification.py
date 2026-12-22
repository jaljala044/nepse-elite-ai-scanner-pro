"""Server-owned, evidence-bound BUY qualification envelopes.

No request-controlled trust flags, policy allow-lists, clocks or freshness
limits are accepted by the production entry point. Adapters must be
server-authenticated and resolve every named gate against the same evidence.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from types import MappingProxyType
import json
import math
import re
from typing import Any, Callable, Mapping
from weakref import WeakKeyDictionary

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_REQUIRED_GATES = (
    "data_quality", "market_regime", "sector_strength", "trend_structure",
    "relative_strength", "volume_confirmation", "broker_trust",
    "liquidity_execution", "corporate_action", "reward_risk",
)
_ALLOWED_HORIZONS = frozenset({"t_plus_2", "swing", "positional", "investment"})
_ACTIVE_POLICY_VERSION = "v3.1.1"
_POLICY_FRESHNESS = MappingProxyType({
    "v3.1.1": timedelta(days=7),
})
class _EnvelopeSeal:
    """Weak-referenceable, unforgeable in-process issuance capability."""


# Weak keys avoid retaining issuance capabilities after their envelopes are discarded.
_ISSUED_ENVELOPES: WeakKeyDictionary[_EnvelopeSeal, tuple[str, Any, Any]] = WeakKeyDictionary()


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


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject ambiguous signed JSON, including duplicate nested members."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_member")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> Any:
    raise ValueError("nonfinite_json_constant")


def _finite_json_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("nonfinite_json_number")
    return parsed


_RFC3339_TIMESTAMP = re.compile(
    r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}"
    r"(?:\.(\d{1,6}))?(?:Z|[+-]\d{2}:\d{2})$"
)
_EXCESS_TIMESTAMP_PRECISION = re.compile(
    r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}"
    r"\.(\d{7,})(?:Z|[+-]\d{2}:\d{2})$"
)


def _timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, str):
        raise QualificationError(field + "_invalid")
    # Accept only the explicit RFC3339 subset below. fromisoformat also accepts
    # arbitrary date/time separators and fractional timezone offsets, and
    # truncates fractional seconds beyond microsecond precision.
    if _EXCESS_TIMESTAMP_PRECISION.fullmatch(value):
        raise QualificationError(field + "_precision_unsupported")
    if not _RFC3339_TIMESTAMP.fullmatch(value):
        raise QualificationError(field + "_invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise QualificationError(field + "_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise QualificationError(field + "_timezone_required")
    try:
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise QualificationError(field + "_invalid") from exc


def _freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        if any(type(k) is not str for k in value):
            raise QualificationError("envelope_nonstring_key")
        return MappingProxyType({k: _freeze(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(v) for v in value)
    if type(value) is float and not math.isfinite(value):
        raise QualificationError("envelope_nonfinite_value")
    if type(value) in (str, int, float, bool) or value is None:
        return value
    raise QualificationError("envelope_contains_unsupported_value")


def _thaw(value: Any) -> Any:
    if isinstance(value, Mapping):
        if any(type(k) is not str for k in value):
            raise QualificationError("envelope_nonstring_key")
        return {k: _thaw(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_thaw(v) for v in value]
    return value


def _canonical_json(value: Any) -> bytes:
    return json.dumps(_thaw(value), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def _envelope_material(*, symbol: str, security_id: str, horizon: str,
                       decision_cutoff: str, policy_version: str,
                       evidence: Any, gates: Any, trusted_eligible: bool,
                       created_at: str) -> dict[str, Any]:
    return {
        "symbol": symbol, "security_id": security_id, "horizon": horizon,
        "decision_cutoff": decision_cutoff, "policy_version": policy_version,
        "evidence": evidence, "gates": gates,
        "trusted_eligible": trusted_eligible, "created_at": created_at,
    }


def _create_qualification_envelope(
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
    now: datetime,
    now_provider: Callable[[], datetime] | None = None,
) -> QualificationEnvelope:
    """Private deterministic seam for tests; never expose through HTTP."""
    current = now
    if current.tzinfo is None or current.utcoffset() is None:
        raise QualificationError("server_clock_timezone_required")
    current = current.astimezone(timezone.utc)
    freshness = _POLICY_FRESHNESS.get(policy_version)
    if freshness is None:
        raise QualificationError("unknown_policy_version")
    cutoff = _timestamp(decision_cutoff, "decision_cutoff")
    if cutoff > current:
        raise QualificationError("future_decision_cutoff")
    if requested_horizon not in _ALLOWED_HORIZONS:
        raise QualificationError("unsupported_horizon")
    if not isinstance(requested_symbol, str) or not requested_symbol.strip():
        raise QualificationError("symbol_required")
    if not isinstance(evidence_record_ids, list) or not evidence_record_ids:
        raise QualificationError("evidence_records_required")
    if any(not isinstance(item, str) or not item.strip() for item in evidence_record_ids):
        raise QualificationError("invalid_evidence_record_id")
    if len(evidence_record_ids) != len(set(evidence_record_ids)):
        raise QualificationError("duplicate_evidence_record_id")

    # Freeze selectors before invoking any deployment callback.
    selected_ids = tuple(evidence_record_ids)
    identity = canonical_security_lookup(requested_symbol.strip().upper())
    if not isinstance(identity, Mapping):
        raise QualificationError("canonical_security_not_found")
    symbol = identity.get("symbol")
    security_id = identity.get("security_id")
    if (not isinstance(symbol, str) or not symbol.strip()
            or not isinstance(security_id, str) or not security_id.strip()):
        raise QualificationError("canonical_identity_incomplete")
    if symbol != requested_symbol.strip().upper():
        raise QualificationError("canonical_symbol_mismatch")

    records: list[Mapping[str, Any]] = []
    evidence_refs: list[Mapping[str, str]] = []
    for record_id in selected_ids:
        record = evidence_record_lookup(record_id)
        if not isinstance(record, Mapping):
            raise QualificationError("evidence_record_missing")
        if record.get("record_id") != record_id:
            raise QualificationError("evidence_record_id_mismatch")
        if record.get("symbol") != symbol:
            raise QualificationError("cross_symbol_evidence_replay")
        if record.get("security_id") != security_id:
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
        if current - available > freshness:
            raise QualificationError("stale_evidence")

        # Bind the original capture bytes and the normalized catalog row
        # independently. A raw capture may contain many rows/slots; it is not
        # required to have the normalized row's metadata at its JSON root.
        payload = record.get("payload_bytes")
        digest = record.get("source_payload_sha256")
        if not isinstance(payload, bytes) or not isinstance(digest, str) or not _SHA256.fullmatch(digest):
            raise QualificationError("evidence_payload_binding_missing")
        if sha256(payload).hexdigest() != digest:
            raise QualificationError("evidence_payload_digest_mismatch")

        normalized_payload = record.get("normalized_record_bytes")
        normalized_digest = record.get("normalized_record_sha256")
        if normalized_payload is not None:
            if (not isinstance(normalized_payload, bytes)
                    or not isinstance(normalized_digest, str)
                    or not _SHA256.fullmatch(normalized_digest)):
                raise QualificationError("evidence_normalized_record_binding_missing")
            if sha256(normalized_payload).hexdigest() != normalized_digest:
                raise QualificationError("evidence_normalized_record_digest_mismatch")
            normalized_record = {
                key: value for key, value in record.items()
                if key not in {
                    "payload_bytes", "normalized_record_bytes",
                    "normalized_record_sha256",
                }
            }
            try:
                payload_record = json.loads(
                    normalized_payload, object_pairs_hook=_unique_json_object,
                    parse_constant=_reject_json_constant,
                    parse_float=_finite_json_float,
                )
            except (UnicodeDecodeError, ValueError, RecursionError) as exc:
                raise QualificationError("evidence_normalized_record_invalid") from exc
            if not isinstance(payload_record, dict) or payload_record != normalized_record:
                raise QualificationError("evidence_normalized_record_mismatch")
        else:
            # Compatibility for producers whose payload is already one
            # normalized JSON row rather than a multi-record raw capture.
            normalized_digest = None
            try:
                payload_record = json.loads(
                    payload, object_pairs_hook=_unique_json_object,
                    parse_constant=_reject_json_constant,
                    parse_float=_finite_json_float,
                )
            except (UnicodeDecodeError, ValueError, RecursionError) as exc:
                raise QualificationError("evidence_payload_schema_invalid") from exc
            if not isinstance(payload_record, dict):
                raise QualificationError("evidence_payload_schema_invalid")

        expected_payload_fields = {
            "schema_version": record.get("schema_version"),
            "record_id": record_id,
            "symbol": symbol,
            "security_id": security_id,
            "horizon": requested_horizon,
            "decision_cutoff": decision_cutoff,
            "available_at": record.get("available_at"),
            "source_id": record.get("source_id"),
        }
        if (not isinstance(expected_payload_fields["schema_version"], str)
                or not expected_payload_fields["schema_version"].strip()
                or not isinstance(expected_payload_fields["source_id"], str)
                or not expected_payload_fields["source_id"].strip()):
            raise QualificationError("evidence_payload_binding_missing")
        if any(payload_record.get(key) != value
               for key, value in expected_payload_fields.items()):
            raise QualificationError("evidence_payload_record_mismatch")
        if (record.get("policy_version") != policy_version
                or payload_record.get("policy_version") != policy_version):
            raise QualificationError("evidence_policy_version_mismatch")
        # Trust labels alone are not proof. The current bronze evidence store
        # stamps captures review_required/provisional and must never authorize BUY.
        if (record.get("source_validation_status") != "verified"
                or record.get("finality_status") != "final"):
            raise QualificationError("evidence_not_independently_verified_and_final")
        trust_tier = record.get("trust_tier")
        if type(trust_tier) is not str or trust_tier not in {"authenticated_store", "producer_manifest"}:
            raise QualificationError("evidence_not_authenticated")
        # Gate math must consume the exact digest-bound payload, not unsigned
        # convenience fields from the storage adapter. Keep authoritative trust
        # metadata separate and override any conflicting raw labels.
        try:
            frozen_record = _freeze({
                **payload_record,
                "source_payload_sha256": digest,
                "normalized_record_sha256": normalized_digest,
                "source_validation_status": record["source_validation_status"],
                "finality_status": record["finality_status"],
                "trust_tier": record["trust_tier"],
            })
        except RecursionError as exc:
            raise QualificationError("evidence_payload_nesting_invalid") from exc
        records.append(frozen_record)
        evidence_ref = {
            "record_id": record_id, "sha256": digest,
            "available_at": record["available_at"],
            "source_id": record["source_id"],
            "policy_version": policy_version,
        }
        if normalized_digest is not None:
            evidence_ref["normalized_sha256"] = normalized_digest
        evidence_refs.append(MappingProxyType(evidence_ref))

    try:
        gates = _freeze(resolve_named_gates(symbol, security_id, requested_horizon, list(records)))
    except RecursionError as exc:
        raise QualificationError("risk_gate_nesting_invalid") from exc
    if not isinstance(gates, Mapping) or set(gates) != set(_REQUIRED_GATES):
        raise QualificationError("named_risk_gates_incomplete")
    expected_gate_binding = {
        "symbol": symbol, "security_id": security_id,
        "horizon": requested_horizon, "decision_cutoff": decision_cutoff,
        "policy_version": policy_version,
        "evidence_record_ids": selected_ids,
        "evidence_sha256s": tuple(ref["sha256"] for ref in evidence_refs),
    }
    normalized_digests = tuple(ref.get("normalized_sha256") for ref in evidence_refs)
    if any(value is not None for value in normalized_digests):
        if any(not isinstance(value, str) or not _SHA256.fullmatch(value)
               for value in normalized_digests):
            raise QualificationError("evidence_normalized_record_binding_incomplete")
        expected_gate_binding["evidence_normalized_sha256s"] = normalized_digests
    for name in _REQUIRED_GATES:
        gate = gates[name]
        if not isinstance(gate, Mapping):
            raise QualificationError("risk_gate_invalid:" + name)
        if gate.get("trusted_eligible") is not True or gate.get("eligible") is not True:
            raise QualificationError("risk_gate_not_trusted_eligible:" + name)
        for binding, expected in expected_gate_binding.items():
            actual = gate.get(binding)
            if binding in {"evidence_record_ids", "evidence_sha256s",
                           "evidence_normalized_sha256s"}:
                actual = tuple(actual) if isinstance(actual, (list, tuple)) else actual
            if actual != expected:
                raise QualificationError("risk_gate_binding_mismatch:" + name + ":" + binding)

    try:
        issued_at = now_provider() if now_provider is not None else now
        if issued_at.tzinfo is None or issued_at.utcoffset() is None:
            raise QualificationError("server_clock_timezone_required")
        issued_at = issued_at.astimezone(timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise QualificationError("server_clock_invalid") from exc
    if cutoff > issued_at:
        raise QualificationError("future_decision_cutoff")
    # Gate resolution may be slow. Recheck evidence at the issuance clock.
    for evidence_ref in evidence_refs:
        available_at = _timestamp(evidence_ref["available_at"], "evidence_available_at")
        if available_at > issued_at:
            raise QualificationError("future_evidence")
        if issued_at - available_at > freshness:
            raise QualificationError("stale_evidence")
    try:
        frozen_evidence = tuple(_freeze(ref) for ref in evidence_refs)
        frozen_gates = _freeze(gates)
    except RecursionError as exc:
        raise QualificationError("envelope_nesting_invalid") from exc
    created = issued_at.isoformat().replace("+00:00", "Z")
    material = _envelope_material(
        symbol=symbol, security_id=security_id, horizon=requested_horizon,
        decision_cutoff=decision_cutoff, policy_version=policy_version,
        evidence=frozen_evidence, gates=frozen_gates,
        trusted_eligible=True, created_at=created,
    )
    try:
        envelope_id = sha256(_canonical_json(material)).hexdigest()
    except (ValueError, TypeError, OverflowError, RecursionError) as exc:
        raise QualificationError("envelope_serialization_invalid") from exc

    # Hashing/freezing may cross an evidence-expiry or cutoff boundary. Sample
    # the server clock again immediately before registering the issuance seal.
    try:
        sealed_at = now_provider() if now_provider is not None else now
        if sealed_at.tzinfo is None or sealed_at.utcoffset() is None:
            raise QualificationError("server_clock_timezone_required")
        sealed_at = sealed_at.astimezone(timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise QualificationError("server_clock_invalid") from exc
    if cutoff > sealed_at:
        raise QualificationError("future_decision_cutoff")
    for evidence_ref in evidence_refs:
        available_at = _timestamp(evidence_ref["available_at"], "evidence_available_at")
        if available_at > sealed_at:
            raise QualificationError("future_evidence")
        if sealed_at - available_at > freshness:
            raise QualificationError("stale_evidence")

    seal = _EnvelopeSeal()
    envelope = QualificationEnvelope(
        envelope_id=envelope_id, symbol=symbol, security_id=security_id,
        horizon=requested_horizon, decision_cutoff=decision_cutoff,
        policy_version=policy_version, evidence=frozen_evidence,
        gates=frozen_gates, trusted_eligible=True, created_at=created,
        _seal=seal,
    )
    # Bind the issuance capability to the exact frozen objects. Replacing
    # evidence with a custom Mapping cannot split digest and freshness views.
    _ISSUED_ENVELOPES[seal] = (envelope_id, frozen_evidence, frozen_gates)
    return envelope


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
) -> QualificationEnvelope:
    """Production entry point: policy and time are selected by this server."""
    return _create_qualification_envelope(
        requested_symbol=requested_symbol,
        requested_horizon=requested_horizon,
        decision_cutoff=decision_cutoff,
        evidence_record_ids=evidence_record_ids,
        canonical_security_lookup=canonical_security_lookup,
        evidence_record_lookup=evidence_record_lookup,
        resolve_named_gates=resolve_named_gates,
        policy_version=_ACTIVE_POLICY_VERSION,
        now=datetime.now(timezone.utc),
        now_provider=lambda: datetime.now(timezone.utc),
    )


def buy_authorized(envelope: QualificationEnvelope | None) -> bool:
    """Recheck current eligibility for an issued, immutable point-in-time envelope.

    Evidence older than the active policy freshness window is no longer BUY
    eligible, even if the original decision envelope was valid when issued.
    """
    try:
        if not (
            type(envelope) is QualificationEnvelope
            and type(envelope._seal) is _EnvelopeSeal
            and type(envelope.envelope_id) is str
            and (issued := _ISSUED_ENVELOPES.get(envelope._seal)) is not None
            and issued[0] == envelope.envelope_id
            and envelope.evidence is issued[1]
            and envelope.gates is issued[2]
            and envelope.trusted_eligible is True
            and type(envelope.evidence) is tuple
            and envelope.evidence
            and all(isinstance(ref, Mapping) for ref in envelope.evidence)
            and isinstance(envelope.gates, Mapping)
            and set(envelope.gates) == set(_REQUIRED_GATES)
            and all(
                isinstance(envelope.gates[name], Mapping)
                and envelope.gates[name].get("trusted_eligible") is True
                and envelope.gates[name].get("eligible") is True
                for name in _REQUIRED_GATES
            )
        ):
            return False
        material = _envelope_material(
            symbol=envelope.symbol, security_id=envelope.security_id,
            horizon=envelope.horizon, decision_cutoff=envelope.decision_cutoff,
            policy_version=envelope.policy_version, evidence=envelope.evidence,
            gates=envelope.gates, trusted_eligible=envelope.trusted_eligible,
            created_at=envelope.created_at,
        )
        freshness = _POLICY_FRESHNESS.get(envelope.policy_version)
        if envelope.policy_version != _ACTIVE_POLICY_VERSION or freshness is None or _SHA256.fullmatch(envelope.envelope_id) is None:
            return False
        if sha256(_canonical_json(material)).hexdigest() != envelope.envelope_id:
            return False
        now = datetime.now(timezone.utc)
        cutoff = _timestamp(envelope.decision_cutoff, "decision_cutoff")
        created = _timestamp(envelope.created_at, "envelope_created_at")
        if cutoff > created or created > now:
            return False
        for evidence_ref in envelope.evidence:
            available = _timestamp(evidence_ref.get("available_at"), "evidence_available_at")
            if available > cutoff or available > now or now - available > freshness:
                return False
        return True
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError, RecursionError):
        return False

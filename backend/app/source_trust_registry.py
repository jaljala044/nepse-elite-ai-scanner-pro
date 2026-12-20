"""Reviewed source trust registry and append-only evidence promotion ledger.

Source identity/trust and legal redistribution rights are distinct controls.
A publisher's own status fields never constitute independent validation.
No source is approved by default: callers must supply a reviewed registry.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
import hashlib
import hmac
import json
import os
import stat
import fcntl
from pathlib import Path
from typing import Any, Iterable


MAX_PROMOTION_LEDGER_BYTES = 64 * 1024 * 1024


RECORD_TYPES = {
    "ohlcv", "index_ohlcv", "market_summary", "floorsheet",
    "sector_membership", "sector_price", "corporate_action",
    "broker_observation",
}

REQUIRED_CHECKS = {
    "ohlcv": {
        "payload_integrity", "source_identity", "schema_mapping",
        "instrument_identity", "session_calendar", "point_in_time",
        "corporate_action_basis", "price_integrity",
    },
    "index_ohlcv": {
        "payload_integrity", "source_identity", "schema_mapping",
        "session_calendar", "point_in_time", "price_integrity",
    },
    "market_summary": {
        "payload_integrity", "source_identity", "schema_mapping",
        "session_calendar", "point_in_time", "market_reconciliation",
    },
    "floorsheet": {
        "payload_integrity", "source_identity", "schema_mapping",
        "session_calendar", "point_in_time", "trade_identity",
        "coverage_completeness",
    },
    "sector_membership": {
        "payload_integrity", "source_identity", "schema_mapping",
        "issuer_identity", "effective_dating",
    },
    "sector_price": {
        "payload_integrity", "source_identity", "schema_mapping",
        "session_calendar", "point_in_time", "constituent_mapping",
    },
    "corporate_action": {
        "payload_integrity", "source_identity", "schema_mapping",
        "issuer_identity", "effective_dating", "official_notice",
    },
    "broker_observation": {
        "payload_integrity", "source_identity", "schema_mapping",
        "broker_identity", "point_in_time",
    },
}

POLICY_STATES = {"review_required", "active", "suspended", "revoked"}
CANONICAL_TRUST_TIERS = {"exchange_primary", "official_registry", "secondary_publisher"}
RIGHTS_STATES = {"unknown", "review_required", "research_only", "internal_use", "redistribution_permitted", "prohibited"}
TRUST_TIERS = {
    "exchange_primary", "official_registry", "licensed_publisher",
    "secondary_publisher", "user_supplied", "derived", "unknown",
}


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a timezone-aware ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be a timezone-aware ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")
    return parsed.astimezone(timezone.utc)


def _sha256(value: str, field: str) -> str:
    if not isinstance(value, str) or len(value) != 64 or any(
        c not in "0123456789abcdef" for c in value.lower()
    ):
        raise ValueError(f"{field} must be a SHA-256 hex digest")
    return value.lower()


@dataclass(frozen=True)
class SourcePolicy:
    source_id: str
    publisher_name: str
    trust_tier: str
    allowed_record_types: tuple[str, ...]
    canonical_record_types: tuple[str, ...]
    status: str
    effective_from: str
    effective_to: str | None
    reviewer: str
    reviewed_at: str
    evidence_refs: tuple[str, ...]
    rights_state: str = "unknown"
    redistribution_allowed: bool = False

    def __post_init__(self) -> None:
        if not self.source_id.strip() or not self.publisher_name.strip():
            raise ValueError("source_id and publisher_name are required")
        if self.trust_tier not in TRUST_TIERS:
            raise ValueError("unsupported trust_tier")
        if self.status not in POLICY_STATES:
            raise ValueError("unsupported source policy status")
        if self.rights_state not in RIGHTS_STATES:
            raise ValueError("unsupported rights_state")
        if not self.reviewer.strip() or not self.evidence_refs or any(
            not ref.strip() for ref in self.evidence_refs
        ):
            raise ValueError("reviewer and non-empty evidence_refs are required")
        allowed = set(self.allowed_record_types)
        canonical = set(self.canonical_record_types)
        if not allowed or not allowed <= RECORD_TYPES or not canonical <= allowed:
            raise ValueError("record types must be supported and canonical types must be allowed")
        if canonical and self.trust_tier not in CANONICAL_TRUST_TIERS:
            raise ValueError("source trust tier is not eligible to supply canonical records")
        if self.trust_tier == "secondary_publisher" and canonical - {"ohlcv", "floorsheet"}:
            raise ValueError("secondary publishers may supply canonical OHLCV and floorsheet records only")
        start = date.fromisoformat(self.effective_from)
        if self.effective_to:
            end = date.fromisoformat(self.effective_to)
            if end < start:
                raise ValueError("effective_to cannot precede effective_from")
        _utc(self.reviewed_at, "reviewed_at")
        if self.redistribution_allowed and self.rights_state != "redistribution_permitted":
            raise ValueError("redistribution requires explicit redistribution_permitted rights")
        if self.rights_state == "redistribution_permitted" and not self.evidence_refs:
            raise ValueError("redistribution requires rights evidence")


def build_source_registry(policies: Iterable[SourcePolicy]) -> dict[str, Any]:
    items = sorted(list(policies), key=lambda item: item.source_id)
    ids = [item.source_id for item in items]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate source_id in registry")
    body = {"schema_version": 1, "sources": [asdict(item) for item in items]}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return {**body, "registry_sha256": hashlib.sha256(canonical.encode()).hexdigest()}



def verify_source_registry(registry: dict[str, Any], expected_sha256: str) -> bool:
    """Verify a loaded registry against a digest pinned in trusted deployment config."""
    expected = _sha256(expected_sha256, "expected_registry_sha256")
    body = {"schema_version": registry.get("schema_version"),
            "sources": registry.get("sources")}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    actual = hashlib.sha256(canonical.encode()).hexdigest()
    return registry.get("registry_sha256") == actual == expected


def _validation_signature_payload(validation: dict[str, Any]) -> bytes:
    unsigned = {key: value for key, value in validation.items() if key != "signature"}
    return json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode("utf-8")


def verify_reviewer_signature(validation: dict[str, Any],
                              reviewer_keys: dict[str, bytes]) -> bool:
    """Verify HMAC-SHA256 review attestation using server-held reviewer secrets."""
    reviewer = validation.get("reviewer")
    signature = validation.get("signature")
    key = reviewer_keys.get(reviewer) if isinstance(reviewer, str) else None
    if not isinstance(key, bytes) or not key or not isinstance(signature, str):
        return False
    expected = hmac.new(key, _validation_signature_payload(validation), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)

def resolve_source_policy(
    registry: dict[str, Any], *, source_id: str, record_type: str,
    session_date: str, decision_time: str,
) -> tuple[SourcePolicy | None, list[str]]:
    reasons: list[str] = []
    if record_type not in RECORD_TYPES:
        return None, ["unsupported_record_type"]
    try:
        parsed_session = date.fromisoformat(session_date)
        cutoff = _utc(decision_time, "decision_time")
        policies = registry.get("sources", [])
        matches = [item for item in policies if item.get("source_id") == source_id]
        if len(matches) != 1:
            return None, ["source_not_registered_or_ambiguous"]
        policy = SourcePolicy(**{
            **matches[0],
            "allowed_record_types": tuple(matches[0]["allowed_record_types"]),
            "canonical_record_types": tuple(matches[0]["canonical_record_types"]),
            "evidence_refs": tuple(matches[0]["evidence_refs"]),
        })
        if policy.status != "active":
            reasons.append("source_policy_not_active")
        if record_type not in policy.allowed_record_types:
            reasons.append("record_type_not_allowed_for_source")
        if record_type not in policy.canonical_record_types:
            reasons.append("source_not_approved_for_canonical_record_type")
        if parsed_session < date.fromisoformat(policy.effective_from):
            reasons.append("source_policy_not_yet_effective_for_session")
        if policy.effective_to and parsed_session > date.fromisoformat(policy.effective_to):
            reasons.append("source_policy_expired_for_session")
        if _utc(policy.reviewed_at, "reviewed_at") > cutoff:
            reasons.append("source_policy_review_occurs_after_decision_time")
        return policy, reasons
    except (KeyError, TypeError, ValueError):
        return None, ["invalid_source_registry_or_decision_metadata"]


def validate_promotion_evidence(
    record: dict[str, Any], *, raw_payload_sha256: str,
    validation: dict[str, Any], decision_time: str,
) -> list[str]:
    reasons: list[str] = []
    record_type = record.get("record_type")
    if record_type not in REQUIRED_CHECKS:
        return ["unsupported_record_type"]
    try:
        digest = _sha256(record.get("source_payload_sha256"), "source_payload_sha256")
        raw_digest = _sha256(raw_payload_sha256, "raw_payload_sha256")
        if digest != raw_digest:
            reasons.append("record_payload_digest_mismatch")
        validation_digest = _sha256(validation.get("payload_sha256"), "validation.payload_sha256")
        if validation_digest != raw_digest:
            reasons.append("validation_payload_digest_mismatch")
        available = _utc(record.get("available_at"), "available_at")
        cutoff = _utc(decision_time, "decision_time")
        validated = _utc(validation.get("validated_at"), "validated_at")
        if available > cutoff:
            reasons.append("record_not_available_at_decision_time")
        if validated > cutoff:
            reasons.append("validation_occurs_after_decision_time")
        if not validation.get("reviewer") or not validation.get("validation_id"):
            reasons.append("validation_reviewer_or_id_missing")
        checks = validation.get("checks", {})
        evidence_refs = validation.get("evidence_refs", {})
        for check in sorted(REQUIRED_CHECKS[record_type]):
            if checks.get(check) != "passed":
                reasons.append(f"required_check_not_passed:{check}")
            refs = evidence_refs.get(check, [])
            if not isinstance(refs, list) or not refs or any(not str(ref).strip() for ref in refs):
                reasons.append(f"independent_evidence_reference_missing:{check}")
    except (TypeError, ValueError):
        reasons.append("invalid_promotion_evidence_metadata")
    return sorted(set(reasons))


def build_promotion_event(
    *, decision_id: str, action: str, record: dict[str, Any],
    registry: dict[str, Any], raw_payload_sha256: str,
    validation: dict[str, Any], decision_time: str,
    trusted_registry_sha256: str, reviewer_keys: dict[str, bytes],
) -> dict[str, Any]:
    if action not in {"promote", "reject", "revoke"}:
        raise ValueError("action must be promote, reject or revoke")
    if not isinstance(decision_id, str) or not decision_id.strip():
        raise ValueError("decision_id is required")
    reasons = []
    if not verify_source_registry(registry, trusted_registry_sha256):
        reasons.append("source_registry_digest_not_trusted")
    if action == "promote":
        policy, policy_reasons = resolve_source_policy(
            registry, source_id=record.get("source_id", ""),
            record_type=record.get("record_type", ""),
            session_date=record.get("session_date", ""),
            decision_time=decision_time,
        )
        reasons.extend(policy_reasons)
        if policy and policy.trust_tier == "secondary_publisher" and record.get("record_type") in {"ohlcv", "floorsheet"}:
            pair = validation.get("two_source_reconciliation", {})
            if not isinstance(pair, dict):
                pair = {}
            source_ids = pair.get("selected_source_ids", [])
            if pair.get("status") != "COMPLETE_EVIDENCED":
                reasons.append("two_source_reconciliation_not_complete_evidenced")
            if (not isinstance(source_ids, list)
                    or any(not isinstance(source_id, str) or not source_id.strip() for source_id in source_ids)
                    or len(set(source_ids)) < 2):
                reasons.append("two_lineage_independent_source_ids_missing")
            lineage_count = pair.get("matching_lineage_count")
            if isinstance(lineage_count, bool) or not isinstance(lineage_count, int) or lineage_count < 2:
                reasons.append("two_lineage_independent_match_not_proven")
            if pair.get("conflicts"):
                investigation = pair.get("mismatch_investigation")
                if not isinstance(investigation, dict):
                    investigation = {}
                refs = investigation.get("evidence_refs")
                if (not isinstance(investigation.get("reason"), str)
                        or not investigation["reason"].strip()
                        or not isinstance(refs, list) or not refs):
                    reasons.append("mismatch_investigation_evidence_missing")
        if not verify_reviewer_signature(validation, reviewer_keys):
            reasons.append("reviewer_signature_invalid_or_untrusted")
        reasons.extend(validate_promotion_evidence(
            record, raw_payload_sha256=raw_payload_sha256,
            validation=validation, decision_time=decision_time,
        ))
    elif action == "revoke":
        if not record.get("record_id"):
            reasons.append("record_id_required_for_revocation")
        if not validation.get("reviewer") or not validation.get("evidence_refs"):
            reasons.append("revocation_reviewer_and_evidence_required")
    body = {
        "schema_version": 1, "decision_id": decision_id, "action": action,
        "record_id": record.get("record_id"), "source_id": record.get("source_id"),
        "record_type": record.get("record_type"),
        "source_payload_sha256": record.get("source_payload_sha256"),
        "decision_time": _utc(decision_time, "decision_time").isoformat().replace("+00:00", "Z"),
        "validation_id": validation.get("validation_id"),
        "reviewer": validation.get("reviewer"),
        "evidence_refs": validation.get("evidence_refs", {}),
        "accepted": action == "promote" and not reasons,
        "reasons": sorted(set(reasons)),
        "registry_sha256": registry.get("registry_sha256"),
        "validation_signature": validation.get("signature"),
    }
    return body


def _event_hash(event: dict[str, Any]) -> str:
    body = {key: value for key, value in event.items() if key not in {"previous_event_sha256", "event_sha256"}}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def append_promotion_event(
    path: str | Path,
    event: dict[str, Any],
    *,
    rotation_config_path: str | Path | None = None,
    rotation_root: str | Path | None = None,
    rotation_signer_id: str | None = None,
    rotation_signing_key: bytes | None = None,
) -> dict[str, Any]:
    """Append a promotion event, advancing an immutable generation when configured.

    Rotation credentials are deployment-owned inputs. When supplied together,
    every append uses the signed continuation-generation protocol; without them,
    a checkpoint remains immutable and ordinary legacy appends retain their
    existing bounded behavior.
    """
    if not isinstance(event, dict):
        raise ValueError("invalid_promotion_event")
    rotation_values = (
        rotation_config_path, rotation_signer_id, rotation_signing_key,
    )
    if any(value is not None for value in rotation_values) or rotation_root is not None:
        if any(value is None for value in rotation_values):
            raise ValueError("incomplete_promotion_ledger_rotation_context")
        from .promotion_ledger_rotation import append_rotated_promotion_event
        config_fd = os.open(
            str(rotation_config_path),
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0),
        )
        try:
            config_stat = os.fstat(config_fd)
            if not stat.S_ISREG(config_stat.st_mode) or config_stat.st_size > 1024 * 1024:
                raise ValueError("promotion_ledger_rotation_config_invalid")
            config_bytes = bytearray()
            while True:
                chunk = os.read(config_fd, 65536)
                if not chunk:
                    break
                config_bytes.extend(chunk)
                if len(config_bytes) > 1024 * 1024:
                    raise ValueError("promotion_ledger_rotation_config_invalid")
        finally:
            os.close(config_fd)
        try:
            config = json.loads(bytes(config_bytes).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("promotion_ledger_rotation_config_invalid") from exc
        if not isinstance(config, dict):
            raise ValueError("promotion_ledger_rotation_config_invalid")
        configured_path = Path(config.get("ledger_path", ""))
        requested_path = Path(path)
        if requested_path != configured_path:
            # A retry may still present a stale checkpoint-generation path.
            # Accept it only beneath the configured rotation root; the writer
            # always reloads and advances the current config pin.
            rotation_root_value = config.get("rotation_root")
            configured_rotation_root = Path(rotation_root_value) if isinstance(rotation_root_value, str) else None
            supplied_rotation_root = Path(rotation_root) if rotation_root is not None else configured_rotation_root
            if configured_rotation_root is None or supplied_rotation_root != configured_rotation_root:
                raise ValueError("promotion_ledger_rotation_path_mismatch")
            # The deployment-owned config is authoritative. Preserve the
            # original wrapper behavior so callers do not have to duplicate
            # this path when retrying with a stale checkpoint-generation path.
            rotation_root = configured_rotation_root
            initial_path_value = config.get("rotation_initial_ledger_path")
            initial_digest = config.get("rotation_initial_ledger_sha256")
            is_initial_alias = (
                isinstance(initial_path_value, str)
                and requested_path == Path(initial_path_value)
                and isinstance(initial_digest, str)
                and len(initial_digest) == 64
            )
            if is_initial_alias:
                try:
                    alias_fd = os.open(
                        requested_path,
                        os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                        | getattr(os, "O_NONBLOCK", 0),
                    )
                    try:
                        alias_stat = os.fstat(alias_fd)
                        if (not stat.S_ISREG(alias_stat.st_mode)
                                or alias_stat.st_size > MAX_PROMOTION_LEDGER_BYTES):
                            raise ValueError("promotion_ledger_rotation_path_mismatch")
                        alias_bytes = bytearray()
                        while True:
                            chunk = os.read(alias_fd, 65536)
                            if not chunk:
                                break
                            alias_bytes.extend(chunk)
                            if len(alias_bytes) > MAX_PROMOTION_LEDGER_BYTES:
                                raise ValueError("promotion_ledger_rotation_path_mismatch")
                    finally:
                        os.close(alias_fd)
                except OSError as exc:
                    raise ValueError("promotion_ledger_rotation_path_mismatch") from exc
                if hashlib.sha256(alias_bytes).hexdigest() != initial_digest:
                    raise ValueError("promotion_ledger_rotation_path_mismatch")
            else:
                if (requested_path.parent != configured_rotation_root
                        or not requested_path.name.startswith("checkpoint-g")
                        or requested_path.is_symlink() or not requested_path.is_file()
                        or requested_path.resolve(strict=True) != requested_path):
                    raise ValueError("promotion_ledger_rotation_path_mismatch")
        if rotation_root is None:
            rotation_root_value = config.get("rotation_root")
            if not isinstance(rotation_root_value, str):
                raise ValueError("promotion_ledger_rotation_path_mismatch")
            rotation_root = Path(rotation_root_value)
        return append_rotated_promotion_event(
            rotation_config_path,
            event,
            rotation_root=rotation_root,
            signer_id=rotation_signer_id,
            signing_key=rotation_signing_key,
        )
    if not isinstance(event, dict):
        raise ValueError("invalid_promotion_event")
    decision_id = event.get("decision_id")
    if not isinstance(decision_id, str) or not decision_id.strip():
        raise ValueError("invalid_decision_id")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Stable sidecar lock coordinates appenders with atomic ledger rotation;
    # the inode lock alone cannot coordinate writers holding stale descriptors.
    lock_path = target.with_name(target.name + ".rotation.lock")
    lock_fd = os.open(
        lock_path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600,
    )
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        # Check the immutable generation marker through a read-only descriptor
        # before attempting a writable open (published checkpoints are 0400).
        try:
            probe_fd = os.open(
                target, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_NONBLOCK", 0),
            )
        except FileNotFoundError:
            probe_fd = None
        if probe_fd is not None:
            try:
                probe_stat = os.fstat(probe_fd)
                if (not stat.S_ISREG(probe_stat.st_mode)
                        or probe_stat.st_size > MAX_PROMOTION_LEDGER_BYTES):
                    raise ValueError("promotion ledger must be a bounded regular file")
                first_line = bytearray()
                while len(first_line) <= MAX_PROMOTION_LEDGER_BYTES:
                    chunk = os.read(probe_fd, 65536)
                    if not chunk:
                        break
                    newline_at = chunk.find(b"\n")
                    first_line.extend(chunk if newline_at < 0 else chunk[:newline_at])
                    if newline_at >= 0:
                        break
                if len(first_line) > MAX_PROMOTION_LEDGER_BYTES:
                    raise ValueError("promotion ledger first event exceeds limit")
                try:
                    first_event = json.loads(first_line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                    first_event = None
                if (isinstance(first_event, dict)
                        and first_event.get("action") == "checkpoint"
                        and str(first_event.get("decision_id", "")).startswith("checkpoint/")):
                    raise ValueError(
                        "promotion_ledger_checkpoint_requires_continuation_protocol"
                    )
            finally:
                os.close(probe_fd)
        fd = os.open(
            target, os.O_RDWR | os.O_CREAT | os.O_APPEND
            | getattr(os, "O_NOFOLLOW", 0), 0o600,
        )
    except BaseException:
        os.close(lock_fd)
        raise
    try:
        # Serialize writers so the size check, predecessor selection and append
        # operate on one stable ledger snapshot.
        fcntl.flock(fd, fcntl.LOCK_EX)
        size = os.fstat(fd).st_size
        if size > MAX_PROMOTION_LEDGER_BYTES:
            raise ValueError("promotion ledger exceeds maximum size")
        os.lseek(fd, 0, os.SEEK_SET)
        raw = bytearray()
        while len(raw) < size:
            chunk = os.read(fd, min(1024 * 1024, size - len(raw)))
            if not chunk:
                raise ValueError("promotion ledger read was incomplete")
            raw.extend(chunk)
        try:
            snapshot = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("cannot append to an invalid promotion ledger") from exc
        existing = verify_promotion_ledger_text(snapshot)
        if not existing["valid"]:
            raise ValueError("cannot append to an invalid promotion ledger")
        if (existing["events"]
                and existing["events"][0].get("action") == "checkpoint"
                and str(existing["events"][0].get("decision_id", "")).startswith("checkpoint/")):
            # A signed checkpoint is an immutable generation snapshot. Until
            # a continuation journal can be authenticated and atomically
            # advanced with its manifest, accepting an append would make the
            # provider reject the exact checkpoint reconstruction on restart.
            raise ValueError(
                "promotion_ledger_checkpoint_requires_continuation_protocol"
            )
        # Legacy malformed decision IDs remain auditable and withheld by the
        # active-record projection. They do not invalidate the hash chain and
        # must not prevent an independently valid, uniquely identified
        # revocation or later decision from being appended.
        normalized = dict(event)
        # The rollback-compatible reader only recognizes "revoke" as the
        # transition that deactivates a previously promoted record. Persist
        # targeted rejection with that compatible action while preserving the
        # originating intent for newer readers and audit consumers.
        record_id = normalized.get("record_id")
        if (normalized.get("action") == "reject"
                and isinstance(record_id, str) and record_id.strip()):
            normalized["decision_action"] = "reject"
            normalized["action"] = "revoke"
        def retry_body(body: dict[str, Any]) -> dict[str, Any]:
            comparable = {k: v for k, v in body.items()
                          if k not in {"previous_event_sha256", "event_sha256"}}
            record = comparable.get("record_id")
            if (comparable.get("action") == "reject"
                    and isinstance(record, str) and record.strip()):
                comparable.setdefault("decision_action", "reject")
                comparable["action"] = "revoke"
            return comparable

        for prior in existing["events"]:
            if prior.get("decision_id") == normalized.get("decision_id"):
                if retry_body(prior) == retry_body(normalized):
                    return {"idempotent": True, "event": prior}
                raise ValueError("decision_id already exists with conflicting event")
        stored = normalized
        stored["previous_event_sha256"] = existing["last_event_sha256"]
        stored["event_sha256"] = _event_hash(stored)
        line = (json.dumps(stored, sort_keys=True, separators=(",", ":")) + "\n").encode()
        separator = b"\n" if size and not raw.endswith(b"\n") else b""
        if size + len(separator) + len(line) > MAX_PROMOTION_LEDGER_BYTES:
            raise ValueError("promotion ledger size limit exceeded")
        payload = separator + line
        written = 0
        try:
            while written < len(payload):
                count = os.write(fd, payload[written:])
                if count <= 0:
                    raise OSError("promotion ledger append made no progress")
                written += count
            os.fsync(fd)
        except BaseException:
            # A partial append (or failed fsync) must not poison the verified
            # predecessor chain. Restore the exact pre-append byte boundary.
            os.ftruncate(fd, size)
            os.fsync(fd)
            raise
        return {"idempotent": False, "event": stored}
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            finally:
                os.close(lock_fd)


def verify_promotion_ledger_text(snapshot: str) -> dict[str, Any]:
    """Verify one immutable ledger snapshot without reopening its source."""
    events = []
    errors = []
    warnings = []
    previous = None
    seen_decisions = set()
    for number, line in enumerate(snapshot.splitlines(), start=1):
        try:
            event = json.loads(line)
            if not isinstance(event, dict):
                raise TypeError("event_must_be_object")
            if event.get("previous_event_sha256") != previous:
                errors.append(f"line_{number}:previous_hash_mismatch")
            if event.get("event_sha256") != _event_hash(event):
                errors.append(f"line_{number}:event_hash_mismatch")
            decision_id = event.get("decision_id")
            if not isinstance(decision_id, str) or not decision_id.strip():
                warnings.append(f"line_{number}:legacy_invalid_decision_id_withheld")
            elif decision_id in seen_decisions:
                errors.append(f"line_{number}:duplicate_decision_id")
            else:
                seen_decisions.add(decision_id)
            previous = event.get("event_sha256")
            events.append(event)
        except (ValueError, TypeError, AttributeError, RecursionError):
            errors.append(f"line_{number}:invalid_json_event")
            break
    return {"valid": not errors, "events": events,
            "last_event_sha256": previous, "errors": errors,
            "warnings": warnings}


def verify_promotion_ledger(path: str | Path) -> dict[str, Any]:
    target = Path(path)
    if not target.exists():
        return verify_promotion_ledger_text("")
    try:
        return verify_promotion_ledger_text(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return {"valid": False, "events": [], "last_event_sha256": None,
                "errors": ["ledger_read_failed"], "warnings": []}

def active_promoted_record_ids(path: str | Path) -> set[str]:
    audit = verify_promotion_ledger(path)
    if not audit["valid"]:
        raise ValueError("promotion ledger integrity check failed")
    state: dict[str, bool] = {}
    for event in audit["events"]:
        record_id = event.get("record_id")
        if not isinstance(record_id, str) or not record_id.strip():
            continue
        decision_id = event.get("decision_id")
        if not isinstance(decision_id, str) or not decision_id.strip():
            state[record_id] = False
        elif event.get("action") == "promote" and event.get("accepted") is True:
            state[record_id] = True
        elif event.get("action") in {"reject", "revoke"}:
            # A record-targeted negative decision supersedes any earlier
            # promotion. Recordless refused events remain audit-only above.
            state[record_id] = False
    return {record_id for record_id, active in state.items() if active and record_id}

"""Deterministic, rollback-compatible promotion-ledger checkpoint projection.

This module only builds and verifies checkpoint bytes. It does not archive,
replace, or mutate a ledger. Deployment orchestration must preserve source
bytes and atomically pin the resulting checkpoint before a provider consumes it.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
from typing import Any

from .source_trust_registry import (
    MAX_PROMOTION_LEDGER_BYTES,
    _event_hash,
    verify_promotion_ledger_text,
)

_CHECKPOINT_PREFIX = "checkpoint/"
_MAX_SIGNER_ID_BYTES = 128
_MAX_SIGNING_KEY_BYTES = 4096


def _compact_json(value: dict[str, Any]) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def build_rollback_compatible_checkpoint(
    source_ledger_bytes: bytes, *, expected_source_head: str,
    _legacy_marker_id: bool = False,
) -> bytes:
    """Build a bounded state projection readable by legacy promote/revoke readers.

    The complete original JSONL must be retained separately as an immutable
    archive. The returned JSONL contains a marker and one latest-state event
    per record. A latest negative/refused decision is persisted as revoke
    because older readers do not understand reject. Original intent and event
    digest remain in checkpoint metadata for audit correlation.
    """
    if type(source_ledger_bytes) is not bytes or not source_ledger_bytes:
        raise ValueError("checkpoint_source_bytes_invalid")
    if len(source_ledger_bytes) > MAX_PROMOTION_LEDGER_BYTES:
        raise ValueError("checkpoint_source_size_limit_exceeded")
    try:
        source_text = source_ledger_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("checkpoint_source_encoding_invalid") from exc

    audit = verify_promotion_ledger_text(source_text)
    if not audit["valid"]:
        raise ValueError("checkpoint_source_ledger_invalid")
    if audit["warnings"]:
        raise ValueError("checkpoint_source_legacy_decision_ids_present")
    source_head = audit["last_event_sha256"]
    if not isinstance(expected_source_head, str) or source_head != expected_source_head:
        raise ValueError("checkpoint_source_head_mismatch")
    if not source_head:
        raise ValueError("checkpoint_source_ledger_empty")

    latest_by_record: dict[str, dict[str, Any]] = {}
    active_by_record: dict[str, dict[str, Any]] = {}
    active_state: dict[str, bool] = {}
    for event in audit["events"]:
        record_id = event.get("record_id")
        if record_id is None and event.get("accepted") is False:
            continue
        if not isinstance(record_id, str) or not record_id.strip():
            raise ValueError("checkpoint_source_record_id_invalid")
        decision_id = event.get("decision_id")
        if not isinstance(decision_id, str) or not decision_id.strip():
            raise ValueError("checkpoint_source_decision_id_invalid")
        latest_by_record[record_id] = event
        # Match active_promoted_record_ids: an accepted promotion activates;
        # a targeted reject/revoke deactivates; a refused promote is audit-only
        # and must not erase an earlier accepted promotion.
        if event.get("action") == "promote":
            if event.get("accepted") is True:
                active_state[record_id] = True
                active_by_record[record_id] = event
        elif event.get("action") in {"reject", "revoke"}:
            active_state[record_id] = False
            active_by_record.pop(record_id, None)

    source_sha256 = hashlib.sha256(source_ledger_bytes).hexdigest()
    # Bind the marker ID to exact source bytes so a later checkpoint generation
    # cannot collide with the marker from the archived previous generation.
    marker_value = source_head if _legacy_marker_id else source_sha256
    marker_id = f"{_CHECKPOINT_PREFIX}{marker_value}"
    if any(event.get("decision_id") == marker_id for event in audit["events"]):
        raise ValueError("checkpoint_marker_decision_id_collision")
    marker = {
        "schema_version": 1,
        "decision_id": marker_id,
        "action": "checkpoint",
        "record_id": None,
        "accepted": False,
        "checkpoint_format": 1,
        "checkpoint_source_sha256": source_sha256,
        "checkpoint_source_head": source_head,
        "checkpoint_record_count": len(latest_by_record),
        "previous_event_sha256": None,
    }
    marker["event_sha256"] = _event_hash(marker)
    events = [marker]
    previous = marker["event_sha256"]

    for record_id in sorted(latest_by_record):
        active = active_state.get(record_id, False)
        latest = latest_by_record[record_id]
        # Keep the accepted promotion body byte-for-byte (apart from chain
        # hashes) so reviewed-capture readback remains valid. If a later
        # refused re-promotion exists, retain that refusal as a second event:
        # legacy active-set readers leave the earlier promotion active, while
        # reviewed-capture readers still see the latest refusal and withhold it.
        originals = [active_by_record[record_id]] if active else [latest]
        if (active and latest.get("action") == "promote"
                and latest.get("accepted") is False
                and latest.get("decision_id") != active_by_record[record_id].get("decision_id")):
            originals.append(latest)
        for original in originals:
            projected = {
                key: value for key, value in original.items()
                if key not in {"previous_event_sha256", "event_sha256"}
            }
            if not active:
                projected.update({
                    "action": "revoke",
                    "accepted": False,
                    "checkpoint_original_action": original.get(
                        "checkpoint_original_action",
                        original.get("decision_action", original.get("action")),
                    ),
                    "checkpoint_original_accepted": original.get(
                        "checkpoint_original_accepted", original.get("accepted"),
                    ),
                    "checkpoint_original_event_sha256": original.get(
                        "checkpoint_original_event_sha256", original.get("event_sha256"),
                    ),
                    "checkpoint_source_head": source_head,
                })
            projected["previous_event_sha256"] = previous
            projected["event_sha256"] = _event_hash(projected)
            events.append(projected)
            previous = projected["event_sha256"]

    checkpoint = b"".join(_compact_json(event) for event in events)
    if len(checkpoint) > MAX_PROMOTION_LEDGER_BYTES:
        raise ValueError("checkpoint_projection_size_limit_exceeded")
    verified = verify_promotion_ledger_text(checkpoint.decode("utf-8"))
    if not verified["valid"] or verified["warnings"]:
        raise ValueError("checkpoint_projection_self_verification_failed")
    return checkpoint


def verify_rollback_compatible_checkpoint(
    checkpoint_bytes: bytes,
    source_ledger_bytes: bytes,
    *,
    expected_checkpoint_sha256: str,
    expected_checkpoint_head: str,
    expected_source_sha256: str,
    expected_source_head: str,
) -> bool:
    """Verify exact checkpoint bytes by deterministic reconstruction from archive bytes."""
    try:
        if type(checkpoint_bytes) is not bytes or len(checkpoint_bytes) > MAX_PROMOTION_LEDGER_BYTES:
            return False
        if hashlib.sha256(checkpoint_bytes).hexdigest() != expected_checkpoint_sha256:
            return False
        checkpoint_audit = verify_promotion_ledger_text(checkpoint_bytes.decode("utf-8"))
        if (not checkpoint_audit["valid"] or checkpoint_audit["warnings"]
                or checkpoint_audit["last_event_sha256"] != expected_checkpoint_head):
            return False
        if hashlib.sha256(source_ledger_bytes).hexdigest() != expected_source_sha256:
            return False
        expected = build_rollback_compatible_checkpoint(
            source_ledger_bytes, expected_source_head=expected_source_head,
        )
        if checkpoint_bytes == expected:
            return True
        # Older signed generations used the source event head in the marker ID.
        # The archive and signed manifest pin exact bytes, so accept that legacy
        # deterministic projection during verification without writing it anew.
        legacy = build_rollback_compatible_checkpoint(
            source_ledger_bytes, expected_source_head=expected_source_head,
            _legacy_marker_id=True,
        )
        return checkpoint_bytes == legacy
    except (UnicodeDecodeError, TypeError, ValueError, RecursionError):
        return False



def verify_rotation_artifacts(
    manifest_bytes: bytes,
    archive_bytes: bytes,
    checkpoint_bytes: bytes,
    *,
    trusted_manifest_sha256: str,
    signer_keys: dict[str, bytes],
    expected_generation: int,
    expected_previous_manifest_sha256: str | None,
) -> dict[str, Any] | None:
    """Verify a signed manifest and the exact archived/checkpoint artifact pair.

    This is a read-only verifier. It does not resolve filesystem paths or
    publish artifacts; callers must confine file access before supplying bytes.
    """
    if not verify_signed_rotation_manifest(
        manifest_bytes,
        trusted_manifest_sha256=trusted_manifest_sha256,
        signer_keys=signer_keys,
        expected_generation=expected_generation,
        expected_previous_manifest_sha256=expected_previous_manifest_sha256,
    ):
        return None
    try:
        manifest = json.loads(manifest_bytes.decode("utf-8"))
        if (len(archive_bytes) != manifest["archive_size"]
                or hashlib.sha256(archive_bytes).hexdigest() != manifest["archive_sha256"]
                or len(checkpoint_bytes) != manifest["checkpoint_size"]
                or hashlib.sha256(checkpoint_bytes).hexdigest() != manifest["checkpoint_sha256"]):
            return None
        if not verify_rollback_compatible_checkpoint(
            checkpoint_bytes,
            archive_bytes,
            expected_checkpoint_sha256=manifest["checkpoint_sha256"],
            expected_checkpoint_head=manifest["checkpoint_head"],
            expected_source_sha256=manifest["archive_sha256"],
            expected_source_head=manifest["source_head"],
        ):
            return None
        return manifest
    except (KeyError, TypeError, ValueError, UnicodeDecodeError, RecursionError):
        return None


_MANIFEST_FIELDS = frozenset({
    "schema_version", "generation", "archive_name", "archive_size",
    "archive_sha256", "source_head", "checkpoint_name", "checkpoint_size",
    "checkpoint_sha256", "checkpoint_head", "previous_manifest_sha256",
    "signer_id", "signature",
})
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SAFE_ARCHIVE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,180}$")


def _manifest_unsigned_payload(manifest: dict[str, Any]) -> bytes:
    unsigned = {key: value for key, value in manifest.items() if key != "signature"}
    return _compact_json(unsigned)


def _valid_manifest_name(value: Any) -> bool:
    return (
        isinstance(value, str)
        and value not in {".", ".."}
        and _SAFE_ARCHIVE_NAME_RE.fullmatch(value) is not None
    )


def build_signed_rotation_manifest(
    *,
    generation: int,
    archive_name: str,
    archive_bytes: bytes,
    source_head: str,
    checkpoint_name: str,
    checkpoint_bytes: bytes,
    checkpoint_head: str,
    previous_manifest_sha256: str | None,
    signer_id: str,
    signing_key: bytes,
) -> bytes:
    """Build a canonical HMAC-SHA256 manifest for one durable rotation generation.

    The signing key is deployment-owned and must never be stored in Git or
    supplied by an HTTP caller. Names are basenames only; the filesystem
    controller is responsible for resolving them beneath its confined roots.
    """
    if type(generation) is not int or generation < 1:
        raise ValueError("rotation_manifest_generation_invalid")
    if (not _valid_manifest_name(archive_name)
            or not _valid_manifest_name(checkpoint_name)
            or archive_name == checkpoint_name):
        raise ValueError("rotation_manifest_name_invalid")
    if type(archive_bytes) is not bytes or not archive_bytes:
        raise ValueError("rotation_manifest_archive_bytes_invalid")
    if type(checkpoint_bytes) is not bytes or not checkpoint_bytes:
        raise ValueError("rotation_manifest_checkpoint_bytes_invalid")
    if (not isinstance(signer_id, str) or not signer_id.strip()
            or len(signer_id.encode("utf-8")) > _MAX_SIGNER_ID_BYTES):
        raise ValueError("rotation_manifest_signer_invalid")
    if (type(signing_key) is not bytes or len(signing_key) < 32
            or len(signing_key) > _MAX_SIGNING_KEY_BYTES):
        raise ValueError("rotation_manifest_signing_key_invalid")
    if not isinstance(source_head, str) or not _SHA256_RE.fullmatch(source_head):
        raise ValueError("rotation_manifest_source_head_invalid")
    if not isinstance(checkpoint_head, str) or not _SHA256_RE.fullmatch(checkpoint_head):
        raise ValueError("rotation_manifest_checkpoint_head_invalid")
    if previous_manifest_sha256 is not None and (
        not isinstance(previous_manifest_sha256, str)
        or not _SHA256_RE.fullmatch(previous_manifest_sha256)
    ):
        raise ValueError("rotation_manifest_previous_digest_invalid")
    if (generation == 1) != (previous_manifest_sha256 is None):
        raise ValueError("rotation_manifest_generation_link_invalid")

    manifest = {
        "schema_version": 1,
        "generation": generation,
        "archive_name": archive_name,
        "archive_size": len(archive_bytes),
        "archive_sha256": hashlib.sha256(archive_bytes).hexdigest(),
        "source_head": source_head,
        "checkpoint_name": checkpoint_name,
        "checkpoint_size": len(checkpoint_bytes),
        "checkpoint_sha256": hashlib.sha256(checkpoint_bytes).hexdigest(),
        "checkpoint_head": checkpoint_head,
        "previous_manifest_sha256": previous_manifest_sha256,
        "signer_id": signer_id,
    }
    signature = hmac.new(
        signing_key, _manifest_unsigned_payload(manifest), hashlib.sha256,
    ).hexdigest()
    return _compact_json({**manifest, "signature": signature})


def verify_signed_rotation_manifest(
    manifest_bytes: bytes,
    *,
    trusted_manifest_sha256: str,
    signer_keys: dict[str, bytes],
    expected_generation: int,
    expected_previous_manifest_sha256: str | None,
) -> bool:
    """Verify manifest digest, strict schema, generation link and trusted HMAC."""
    try:
        if type(manifest_bytes) is not bytes or not manifest_bytes:
            return False
        if not isinstance(trusted_manifest_sha256, str) or not _SHA256_RE.fullmatch(
            trusted_manifest_sha256
        ):
            return False
        if hashlib.sha256(manifest_bytes).hexdigest() != trusted_manifest_sha256:
            return False
        if type(expected_generation) is not int or expected_generation < 1:
            return False
        if expected_previous_manifest_sha256 is not None and (
            not isinstance(expected_previous_manifest_sha256, str)
            or not _SHA256_RE.fullmatch(expected_previous_manifest_sha256)
        ):
            return False

        def unique_object(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate_manifest_key")
                result[key] = value
            return result

        manifest = json.loads(
            manifest_bytes.decode("utf-8"),
            object_pairs_hook=unique_object,
        )
        if not isinstance(manifest, dict) or set(manifest) != _MANIFEST_FIELDS:
            return False
        if type(manifest.get("schema_version")) is not int or manifest["schema_version"] != 1:
            return False
        if type(manifest.get("generation")) is not int or manifest["generation"] != expected_generation:
            return False
        if manifest.get("previous_manifest_sha256") != expected_previous_manifest_sha256:
            return False
        if (expected_generation == 1) != (expected_previous_manifest_sha256 is None):
            return False
        if not _valid_manifest_name(manifest.get("archive_name")):
            return False
        if (not _valid_manifest_name(manifest.get("checkpoint_name"))
                or manifest["archive_name"] == manifest["checkpoint_name"]):
            return False
        for field in ("archive_size", "checkpoint_size"):
            if type(manifest.get(field)) is not int or manifest[field] < 1:
                return False
        for field in (
            "archive_sha256", "source_head", "checkpoint_sha256", "checkpoint_head",
        ):
            if not isinstance(manifest.get(field), str) or not _SHA256_RE.fullmatch(
                manifest[field]
            ):
                return False
        signer_id = manifest.get("signer_id")
        signature = manifest.get("signature")
        if (not isinstance(signer_id, str) or not signer_id.strip()
                or len(signer_id.encode("utf-8")) > _MAX_SIGNER_ID_BYTES):
            return False
        if not isinstance(signature, str) or not _SHA256_RE.fullmatch(signature):
            return False
        key = signer_keys.get(signer_id)
        if (type(key) is not bytes or len(key) < 32
                or len(key) > _MAX_SIGNING_KEY_BYTES):
            return False
        expected = hmac.new(
            key, _manifest_unsigned_payload(manifest), hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, signature)
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError, RecursionError):
        return False

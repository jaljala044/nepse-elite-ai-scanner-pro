"""Deterministic, rollback-compatible promotion-ledger checkpoint projection.

This module only builds and verifies checkpoint bytes. It does not archive,
replace, or mutate a ledger. Deployment orchestration must preserve source
bytes and atomically pin the resulting checkpoint before a provider consumes it.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from .source_trust_registry import (
    MAX_PROMOTION_LEDGER_BYTES,
    _event_hash,
    verify_promotion_ledger_text,
)

_CHECKPOINT_PREFIX = "checkpoint/"


def _compact_json(value: dict[str, Any]) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def build_rollback_compatible_checkpoint(
    source_ledger_bytes: bytes, *, expected_source_head: str,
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

    marker_id = f"{_CHECKPOINT_PREFIX}{source_head}"
    if any(event.get("decision_id") == marker_id for event in audit["events"]):
        raise ValueError("checkpoint_marker_decision_id_collision")

    source_sha256 = hashlib.sha256(source_ledger_bytes).hexdigest()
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
        original = latest_by_record[record_id]
        active = original.get("action") == "promote" and original.get("accepted") is True
        projected = {
            key: value for key, value in original.items()
            if key not in {"previous_event_sha256", "event_sha256"}
        }
        projected.update({
            "action": "promote" if active else "revoke",
            "accepted": bool(active),
            "checkpoint_original_action": original.get("decision_action", original.get("action")),
            "checkpoint_original_accepted": original.get("accepted"),
            "checkpoint_original_event_sha256": original.get("event_sha256"),
            "checkpoint_source_head": source_head,
            "previous_event_sha256": previous,
        })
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
        return checkpoint_bytes == expected
    except (UnicodeDecodeError, TypeError, ValueError, RecursionError):
        return False

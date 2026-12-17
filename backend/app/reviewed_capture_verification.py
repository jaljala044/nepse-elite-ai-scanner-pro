"""Read-only verification of a reviewed normalized row and its raw capture.

Reuses the existing source registry, reviewer HMAC, and promotion ledger.
This is an isolated prerequisite, not a BUY adapter or a promotion writer.
Deployment must supply the registry, ledger-head and full ledger snapshot pins and reviewer keys
from trusted configuration, never from a request or a bronze record.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path
from types import MappingProxyType
from dataclasses import dataclass
from typing import Mapping
from typing import Any

from .source_trust_registry import (
    MAX_PROMOTION_LEDGER_BYTES, _utc, build_promotion_event,
    verify_promotion_ledger_text, verify_reviewer_signature, verify_source_registry,
)


_MAX_IDENTITY_MANIFEST_BYTES = 32 * 1024 * 1024


def _read_bounded_regular_file(path: str | Path, *, limit: int) -> bytes:
    """Read one bounded regular-file descriptor without following symlinks."""
    if type(limit) is not int or limit <= 0:
        raise ValueError("artifact_size_limit_invalid")
    flags = (os.O_RDONLY | getattr(os, "O_CLOEXEC", 0)
             | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    descriptor = os.open(str(path), flags)
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode) or before.st_size > limit:
            raise ValueError("artifact_file_type_or_size_invalid")
        chunks = []
        total = 0
        while True:
            chunk = os.read(descriptor, min(65536, limit + 1 - total))
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise ValueError("artifact_size_limit_exceeded")
            chunks.append(chunk)
        after = os.fstat(descriptor)
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns,
                before.st_ctime_ns) != (after.st_dev, after.st_ino, after.st_size,
                                        after.st_mtime_ns, after.st_ctime_ns):
            raise ValueError("artifact_changed_during_read")
        return b"".join(chunks)
    finally:
        os.close(descriptor)


def normalized_record_sha256(record: dict[str, Any]) -> str:
    """Digest the complete normalized object, including its catalog record ID."""
    return hashlib.sha256(json.dumps(
        record, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")).hexdigest()


_PAYLOAD_SEAL = object()
_CACHE_SEAL = object()


@dataclass(frozen=True)
class _VerifiedPayload:
    """Immutable exact raw bytes plus the digest computed when first read."""
    data: bytes
    sha256: str
    seal: object


def _make_verified_payload(data: bytes) -> _VerifiedPayload:
    if not isinstance(data, bytes) or not data:
        raise ValueError("verified_payload_bytes_invalid")
    return _VerifiedPayload(data, hashlib.sha256(data).hexdigest(), _PAYLOAD_SEAL)


def _is_verified_payload(value: Any) -> bool:
    return (type(value) is _VerifiedPayload and value.seal is _PAYLOAD_SEAL
            and isinstance(value.data, bytes) and bool(value.data)
            and isinstance(value.sha256, str)
            and len(value.sha256) == 64
            and all(char in "0123456789abcdef" for char in value.sha256))


class VerifiedPayloadCache:
    """Evaluation-local cache; entries cannot be caller-supplied digest tuples."""
    __slots__ = ("_entries", "_seal")

    def __init__(self):
        self._entries = {}
        self._seal = _CACHE_SEAL

    def _valid(self) -> bool:
        return type(self) is VerifiedPayloadCache and self._seal is _CACHE_SEAL

    def _lookup(self, key):
        if not self._valid():
            return False, None
        if key not in self._entries:
            return False, None
        value = self._entries[key]
        if not _is_verified_payload(value):
            return True, None
        return True, value

    def _store(self, key, value: _VerifiedPayload) -> bool:
        if not self._valid() or not _is_verified_payload(value):
            return False
        self._entries[key] = value
        return True

    def _find_buffer(self, data: bytes) -> _VerifiedPayload | None:
        if not self._valid():
            return None
        for value in self._entries.values():
            if _is_verified_payload(value) and value.data is data:
                return value
        return None

    def _total_bytes(self) -> int:
        if not self._valid():
            return 0
        return sum(len(value.data) for value in self._entries.values()
                   if _is_verified_payload(value))


@dataclass(frozen=True)
class _VerifiedLedgerSnapshot:
    """Internal evaluation-local index; never accept from HTTP or catalog rows."""
    path: Path
    sha256: str
    head: str
    latest_by_record: Mapping[str, bytes]


def load_verified_ledger_snapshot(
    ledger_path: str | Path, *, trusted_ledger_sha256: str, trusted_ledger_head: str,
    snapshot_bytes: bytes | None = None,
) -> _VerifiedLedgerSnapshot:
    """Verify one pinned bounded snapshot; reuse preloaded bytes when supplied."""
    path = Path(ledger_path)
    if snapshot_bytes is None:
        snapshot = _read_bounded_regular_file(path, limit=MAX_PROMOTION_LEDGER_BYTES)
    elif type(snapshot_bytes) is bytes and len(snapshot_bytes) <= MAX_PROMOTION_LEDGER_BYTES:
        snapshot = snapshot_bytes
    else:
        raise ValueError("promotion_snapshot_size_or_type_invalid")
    if hashlib.sha256(snapshot).hexdigest() != trusted_ledger_sha256:
        raise ValueError("promotion_snapshot_digest_mismatch")
    audit = verify_promotion_ledger_text(snapshot.decode("utf-8"))
    if (not audit["valid"] or not trusted_ledger_head
            or audit["last_event_sha256"] != trusted_ledger_head):
        raise ValueError("promotion_snapshot_invalid")
    latest = {}
    for event in audit["events"]:
        record_id = event.get("record_id")
        if not isinstance(record_id, str) or not record_id.strip():
            # Any explicitly refused event without a record is audit-only.
            # It cannot authorize, revoke or replace a per-record decision.
            if event.get("accepted") is False:
                continue
            raise ValueError("promotion_snapshot_record_id_invalid")
        latest[record_id] = json.dumps(event, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return _VerifiedLedgerSnapshot(path, trusted_ledger_sha256, trusted_ledger_head,
                                   MappingProxyType(latest))


def verify_reviewed_capture(
    *,
    record: dict[str, Any],
    raw_payload: bytes | _VerifiedPayload,
    validation: dict[str, Any],
    registry: dict[str, Any],
    trusted_registry_sha256: str,
    ledger_path: str | Path,
    trusted_ledger_head: str,
    trusted_ledger_sha256: str,
    reviewer_keys: dict[str, bytes],
    expected_symbol: str,
    expected_security_id: str,
    expected_horizon: str,
    expected_cutoff: str,
    expected_policy_version: str,
    decision_id: str,
    _ledger_snapshot: _VerifiedLedgerSnapshot | None = None,
) -> bool:
    """Verify a pinned promotion without changing any bronze status or issuing BUY.

    The reviewer signature must bind BOTH the exact original capture digest
    and the complete normalized record digest, plus the decision context.
    The latest ledger decision for this record must be the reconstructed,
    accepted promotion. Missing configuration or malformed evidence fails closed.
    The caller must independently resolve canonical identity and current policy.
    """
    try:
        if not isinstance(record, dict) or not isinstance(validation, dict):
            return False
        if type(raw_payload) is _VerifiedPayload:
            if not _is_verified_payload(raw_payload):
                return False
            raw_digest = raw_payload.sha256
        elif isinstance(raw_payload, bytes) and raw_payload:
            raw_digest = hashlib.sha256(raw_payload).hexdigest()
        else:
            return False
        context = {
            "symbol": expected_symbol, "security_id": expected_security_id,
            "horizon": expected_horizon, "policy_version": expected_policy_version,
        }
        if any(not isinstance(v, str) or not v.strip() for v in context.values()):
            return False
        if any(record.get(k) != v for k, v in context.items()):
            return False
        stored_cutoff = record.get("decision_cutoff")
        if (not isinstance(stored_cutoff, str) or not stored_cutoff.strip()
                or _utc(stored_cutoff, "record_decision_cutoff")
                != _utc(expected_cutoff, "expected_cutoff")):
            return False
        # Signature and normalized-record checks retain the exact stored
        # spelling; the request is compared by instant only.
        if not all(isinstance(record.get(k), str) and record[k].strip()
                   for k in ("record_id", "source_id", "parser_version", "schema_version")):
            return False
        if record.get("source_payload_sha256") != raw_digest:
            return False
        binding = {
            **context,
            "decision_cutoff": stored_cutoff,
            "record_id": record["record_id"],
            "source_id": record["source_id"],
            "record_type": record.get("record_type"),
            "parser_version": record["parser_version"],
            "schema_version": record["schema_version"],
            "payload_sha256": raw_digest,
            "normalized_record_sha256": normalized_record_sha256(record),
            "registry_sha256": trusted_registry_sha256,
            "decision_id": decision_id,
        }
        if any(validation.get(k) != v for k, v in binding.items()):
            return False
        if not verify_source_registry(registry, trusted_registry_sha256):
            return False
        if not verify_reviewer_signature(validation, reviewer_keys):
            return False
        if _utc(validation["validated_at"], "validated_at") < _utc(
            record["available_at"], "available_at"
        ):
            return False
        snapshot = _ledger_snapshot
        if snapshot is None:
            snapshot = load_verified_ledger_snapshot(
                ledger_path, trusted_ledger_sha256=trusted_ledger_sha256,
                trusted_ledger_head=trusted_ledger_head,
            )
        if (type(snapshot) is not _VerifiedLedgerSnapshot
                or snapshot.path != Path(ledger_path)
                or snapshot.sha256 != trusted_ledger_sha256
                or snapshot.head != trusted_ledger_head):
            return False
        event_bytes = snapshot.latest_by_record.get(record["record_id"])
        if event_bytes is None:
            return False
        latest = json.loads(event_bytes)
        expected = build_promotion_event(
            decision_id=decision_id, action="promote", record=record,
            registry=registry, raw_payload_sha256=raw_digest,
            validation=validation, decision_time=stored_cutoff,
            trusted_registry_sha256=trusted_registry_sha256,
            reviewer_keys=reviewer_keys,
        )
        actual = {k: v for k, v in latest.items()
                  if k not in {"event_sha256", "previous_event_sha256"}}
        return (expected.get("accepted") is True
                and actual.get("accepted") is True
                and actual == expected)
    except (AttributeError, KeyError, OSError, TypeError, ValueError, OverflowError, RecursionError):
        return False

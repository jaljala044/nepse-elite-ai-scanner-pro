"""Server-side, allowlisted artifact loader for Part 2 intelligence snapshots.

The registry is deployment-controlled configuration, never request data. A
registry entry pins an immutable payload path and SHA-256 digest. This module
does not fetch external websites or treat uploaded CSVs as trusted sources.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from decimal import Decimal, InvalidOperation
import json
import os
import stat
from math import isfinite
from pathlib import Path, PurePosixPath
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from .market_intelligence_snapshot import REQUIRED_MODULES


class TrustedArtifactError(ValueError):
    """Raised when a deployment-pinned artifact cannot be safely admitted."""


def strict_json_loads(raw: bytes, *, exact_numbers: bool = False) -> Any:
    """Reject ambiguous JSON rather than accepting the final duplicate key."""
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise TrustedArtifactError("duplicate_json_key")
            result[key] = value
        return result

    def invalid_constant(value):
        raise TrustedArtifactError("nonfinite_json_constant")

    def finite_float(value):
        parsed = float(value)
        if not isfinite(parsed):
            raise TrustedArtifactError("nonfinite_json_constant")
        if exact_numbers:
            try:
                return Decimal(value)
            except InvalidOperation:
                raise TrustedArtifactError("nonfinite_json_constant") from None
        return parsed

    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs,
                          parse_constant=invalid_constant, parse_float=finite_float)
    except RecursionError:
        raise TrustedArtifactError("payload_nesting_too_deep") from None
    # Bound traversal and comparisons downstream, irrespective of the
    # interpreter's configurable decoder recursion limit.
    pending = [(data, 0)]
    while pending:
        value, depth = pending.pop()
        if depth > 128:
            raise TrustedArtifactError("payload_nesting_too_deep")
        if isinstance(value, dict):
            pending.extend((child, depth + 1) for child in value.values())
        elif isinstance(value, list):
            pending.extend((child, depth + 1) for child in value)
    return data


def _timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, str):
        raise TrustedArtifactError(f"{field}_must_be_timezone_aware")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise TrustedArtifactError(f"{field}_must_be_timezone_aware") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise TrustedArtifactError(f"{field}_must_be_timezone_aware")
    try:
        return parsed.astimezone(timezone.utc)
    except OverflowError:
        raise TrustedArtifactError(f"{field}_out_of_range") from None


def _valid_coverage(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return False
    if isinstance(value, Decimal) and not value.is_finite():
        return False
    return 0 < value <= 1 and 0 < float(value) <= 1


def resolve_artifact_path(path: Path) -> Path:
    """Normalize path resolution failures without leaking private paths."""
    try:
        return path.resolve(strict=True)
    except (OSError, RuntimeError):
        raise TrustedArtifactError("artifact_path_unavailable") from None


def read_regular_artifact(path: Path, *, max_bytes: int | None = None) -> bytes:
    """Reject special files before reading; check the opened descriptor too."""
    try:
        if not stat.S_ISREG(path.stat().st_mode):
            raise TrustedArtifactError("artifact_not_regular_file")
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise TrustedArtifactError("artifact_not_regular_file")
            if max_bytes is None:
                return stream.read()
            if info.st_size > max_bytes:
                raise TrustedArtifactError("artifact_size_limit_exceeded")
            raw = stream.read(max_bytes + 1)
            if len(raw) > max_bytes:
                raise TrustedArtifactError("artifact_size_limit_exceeded")
            return raw
    except OSError:
        raise TrustedArtifactError("artifact_path_unavailable") from None


def _safe_payload_path(root: Path, relative: Any) -> Path:
    if not isinstance(relative, str) or not relative.strip():
        raise TrustedArtifactError("payload_path_missing")
    posix = PurePosixPath(relative)
    if posix.is_absolute() or ".." in posix.parts or "\\" in relative:
        raise TrustedArtifactError("payload_path_unsafe")
    root_resolved = resolve_artifact_path(root)
    path = resolve_artifact_path(root_resolved / relative)
    if path != root_resolved and root_resolved not in path.parents:
        raise TrustedArtifactError("payload_path_escapes_store")
    return path


class TrustedArtifactStore:
    """Load only artifacts pinned by server-owned registry configuration.

    registry schema:
      {module: {source_id, payload_path, payload_sha256, evidence_ids,
                as_of_date, available_at, status, coverage_ratio,
                finality_status, source_validation_status}}

    The registry must come from deployment configuration with write access
    restricted to the ingestion/approval service. Hashes supplied by API
    clients are never consulted.
    """

    def __init__(self, root: str | Path, registry: Mapping[str, Any], *,
                 max_age_days: int = 7, max_payload_bytes: int | None = None) -> None:
        self.root = Path(root)
        self.registry = registry
        if isinstance(max_age_days, bool) or not isinstance(max_age_days, int) or max_age_days < 0:
            raise ValueError("max_age_days_must_be_nonnegative_integer")
        self.max_age_days = max_age_days
        self.max_payload_bytes = max_payload_bytes

    def load(self, *, decision_date: str, decision_time: str,
             required_modules: tuple[str, ...] = REQUIRED_MODULES,
             exact_payload_numbers: bool = False) -> dict[str, dict]:
        try:
            cutoff_date = date.fromisoformat(decision_date)
        except (TypeError, ValueError):
            raise TrustedArtifactError("decision_date_must_be_iso_date") from None
        cutoff = _timestamp(decision_time, "decision_time")
        try:
            local_date = cutoff.astimezone(ZoneInfo("Asia/Kathmandu")).date()
        except OverflowError:
            raise TrustedArtifactError("decision_time_out_of_range") from None
        if local_date < cutoff_date:
            raise TrustedArtifactError("decision_time_precedes_decision_date")
        if not isinstance(self.registry, Mapping):
            raise TrustedArtifactError("server_registry_invalid")

        output: dict[str, dict] = {}
        for module in required_modules:
            entry = self.registry.get(module)
            if not isinstance(entry, Mapping):
                continue
            try:
                source_id = entry.get("source_id")
                if not isinstance(source_id, str) or not source_id.strip():
                    raise TrustedArtifactError("source_id_missing")
                evidence_ids = entry.get("evidence_ids")
                if (not isinstance(evidence_ids, list) or not evidence_ids
                        or any(not isinstance(item, str) or not item.strip() for item in evidence_ids)
                        or len(evidence_ids) != len(set(evidence_ids))):
                    raise TrustedArtifactError("evidence_ids_missing_or_duplicate")

                as_of = date.fromisoformat(str(entry.get("as_of_date")))
                if as_of > cutoff_date:
                    raise TrustedArtifactError("artifact_as_of_after_decision_date")
                if cutoff_date - as_of > timedelta(days=self.max_age_days):
                    raise TrustedArtifactError("artifact_stale")

                available_at = _timestamp(entry.get("available_at"), "available_at")
                if available_at > cutoff:
                    raise TrustedArtifactError("artifact_available_after_decision_time")
                payload_path = _safe_payload_path(self.root, entry.get("payload_path"))
                raw = read_regular_artifact(payload_path, max_bytes=self.max_payload_bytes)
                expected_hash = entry.get("payload_sha256")
                actual_hash = sha256(raw).hexdigest()
                if (not isinstance(expected_hash, str) or len(expected_hash) != 64
                        or actual_hash != expected_hash.lower()):
                    raise TrustedArtifactError("payload_sha256_mismatch")

                data = strict_json_loads(raw, exact_numbers=exact_payload_numbers)
                if not isinstance(data, dict):
                    raise TrustedArtifactError("payload_must_be_json_object")
                if entry.get("source_validation_status") != "verified":
                    raise TrustedArtifactError("source_not_verified")
                if entry.get("finality_status") != "final":
                    raise TrustedArtifactError("source_finality_not_verified")
                coverage = entry.get("coverage_ratio")
                if not _valid_coverage(coverage):
                    raise TrustedArtifactError("coverage_ratio_invalid")
                status = entry.get("status")
                if status not in {"observed", "research_only", "descriptive_only"}:
                    raise TrustedArtifactError("artifact_status_not_admissible")

                calendar_id = entry.get("session_calendar_id")
                if not isinstance(calendar_id, str) or not calendar_id.strip():
                    raise TrustedArtifactError("session_calendar_id_missing")
                context = {"session_calendar_id": calendar_id}
                price_modules = {
                    "market_health", "index_intelligence", "sector_rotation",
                    "relative_strength", "wyckoff", "market_structure",
                }
                if module in price_modules:
                    action_status = entry.get("corporate_action_status")
                    if action_status not in {"verified", "confirmed_none"}:
                        raise TrustedArtifactError("corporate_action_status_unverified")
                    context["corporate_action_status"] = action_status
                if module in {"sector_rotation", "broker_sector_rotation"}:
                    membership_status = entry.get("sector_membership_status")
                    membership_version = entry.get("sector_membership_version")
                    if membership_status != "verified" or not isinstance(membership_version, str) or not membership_version.strip():
                        raise TrustedArtifactError("sector_membership_version_unverified")
                    context["sector_membership_status"] = membership_status
                    context["sector_membership_version"] = membership_version
                if module in {"broker_profiles", "broker_sector_rotation"}:
                    broker_status = entry.get("broker_code_mapping_status")
                    broker_coverage = entry.get("broker_identity_coverage_ratio")
                    if broker_status != "verified":
                        raise TrustedArtifactError("broker_code_mapping_unverified")
                    if not _valid_coverage(broker_coverage):
                        raise TrustedArtifactError("broker_identity_coverage_invalid")
                    context["broker_code_mapping_status"] = broker_status
                    context["broker_identity_coverage_ratio"] = float(broker_coverage)

                output[module] = {
                    "status": status,
                    "as_of_date": as_of.isoformat(),
                    "available_at": available_at.isoformat(),
                    "session_calendar_id": calendar_id,
                    "quality_context": context,
                    "source_ids": [source_id],
                    "evidence_ids": list(evidence_ids),
                    "coverage_ratio": float(coverage),
                    "source_validation_status": "verified",
                    "finality_status": "final",
                    "evidence_gate_passed": True,
                    "data": data,
                }
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
                # Preserve explicit failure reasons without admitting partial data.
                reason = str(exc) or "artifact_unavailable"
                output[module] = {"status": "unavailable", "rejection_reason": reason}
        return output


def build_trusted_market_snapshot(store: TrustedArtifactStore, *,
                                  decision_date: str, decision_time: str) -> dict:
    """Load pinned server-side artifacts and pass only admitted envelopes onward."""
    from .market_intelligence_snapshot import build_market_intelligence_snapshot

    artifacts = store.load(decision_date=decision_date, decision_time=decision_time)
    return build_market_intelligence_snapshot(
        artifacts, decision_date=decision_date, decision_time=decision_time
    )

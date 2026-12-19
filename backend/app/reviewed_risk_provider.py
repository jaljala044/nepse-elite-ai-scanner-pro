"""Deployment-owned research provider; never authorizes recommendations.

Only an explicitly installed server configuration can read reviewed evidence.
No automatic environment discovery, credentials in HTTP, or bronze promotion.
"""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any
import base64
import hashlib
import json
import math
import os
import re
import stat

from .v31_orchestrator import evaluate_reviewed_candidate
from .source_trust_registry import MAX_PROMOTION_LEDGER_BYTES


class ReviewedRiskProvider:
    """Own a private copy of trusted deployment configuration.

    Installation is an internal startup operation, not an HTTP action.
    The deployment operator must independently approve the pins and keys.
    """
    def __init__(self, *, manifest_path: Path, manifest_sha256: str,
                 database_path: Path, capture_root: Path,
                 registry: dict, registry_sha256: str,
                 ledger_path: Path, ledger_head: str, ledger_sha256: str,
                 reviewer_keys: dict[str, bytes], attestations: dict,
                 session_calendar: dict):
        self._config = deepcopy(dict(
            manifest_path=manifest_path, manifest_sha256=manifest_sha256,
            database_path=database_path, capture_root=capture_root,
            registry=registry, registry_sha256=registry_sha256,
            ledger_path=ledger_path, ledger_head=ledger_head,
            ledger_sha256=ledger_sha256, reviewer_keys=reviewer_keys,
            attestations=attestations, session_calendar=session_calendar,
        ))

    def evaluate(self, *, symbol: str, horizon: str, decision_cutoff: str,
                 record_ids: list[str]) -> dict[str, Any]:
        selected_ids = tuple(record_ids)
        # Keep the deployment-wide catalog private, but copy only attestations
        # used by this bounded evaluation. Missing IDs remain missing so the
        # snapshot evaluator denies them rather than silently substituting.
        selected = {
            record_id: self._config["attestations"][record_id]
            for record_id in selected_ids
            if record_id in self._config["attestations"]
        }
        request_config = {
            key: value for key, value in self._config.items()
            if key != "attestations"
        }
        request_config["attestations"] = deepcopy(selected)
        return evaluate_reviewed_candidate(
            symbol=symbol, horizon=horizon, decision_cutoff=decision_cutoff,
            record_ids=list(selected_ids), **request_config,
        )


_CONFIG_FIELDS = frozenset({
    "schema_version", "manifest_path", "manifest_sha256",
    "database_path", "capture_root", "registry_path", "registry_file_sha256", "registry_sha256",
    "ledger_path", "ledger_head", "ledger_sha256",
    "reviewer_keys_b64", "attestations_path", "attestations_sha256",
    "session_calendar_path", "session_calendar_sha256",
})

_ROTATION_CONFIG_FIELDS = frozenset({
    "rotation_root", "rotation_manifest_path", "rotation_manifest_sha256",
    "rotation_generation", "rotation_previous_manifest_sha256",
    "rotation_signer_keys_b64",
})
_ROTATION_INITIAL_PATH_FIELDS = frozenset({
    "rotation_initial_ledger_path", "rotation_initial_ledger_sha256",
})
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_MAX_CONFIG_BYTES = 1024 * 1024
_MAX_REGISTRY_BYTES = 4 * 1024 * 1024
_MAX_MANIFEST_BYTES = 32 * 1024 * 1024
_MAX_LEDGER_BYTES = MAX_PROMOTION_LEDGER_BYTES
_MAX_ATTESTATIONS_BYTES = 32 * 1024 * 1024
_MAX_SESSION_CALENDAR_BYTES = 16 * 1024 * 1024


def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


def _reject_json_constant(_value):
    raise ValueError("nonfinite_json_constant")


def _finite_json_float(value):
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("nonfinite_json_number")
    return parsed


def _read_regular_file(path_value: str, *, limit: int,
                       private: bool = False) -> bytes:
    """Read a bounded regular file without following a final symlink."""
    if not isinstance(path_value, str) or not path_value.strip():
        raise ValueError("configuration_path_missing")
    path = Path(path_value)
    if not path.is_absolute():
        raise ValueError("configuration_path_must_be_absolute")
    flags = (os.O_RDONLY | getattr(os, "O_CLOEXEC", 0)
             | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    descriptor = os.open(str(path), flags)
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError("configuration_file_type_or_size_invalid")
        mode = stat.S_IMODE(info.st_mode)
        if private and mode & 0o077:
            raise ValueError("configuration_file_permissions_invalid")
        if mode & 0o022:
            raise ValueError("configuration_file_writable_by_group_or_other")
        chunks = []
        total = 0
        while True:
            chunk = os.read(descriptor, min(65536, limit + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > limit:
                raise ValueError("configuration_file_size_limit_exceeded")
        return b"".join(chunks)
    finally:
        os.close(descriptor)


def _read_pinned_json(path_value: str, expected_sha256: str, *,
                      limit: int) -> tuple[dict, bytes]:
    if not isinstance(expected_sha256, str) or not _SHA256.fullmatch(expected_sha256):
        raise ValueError("configuration_digest_invalid")
    raw = _read_regular_file(path_value, limit=limit)
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("configuration_digest_mismatch")
    try:
        value = json.loads(
            raw.decode(json.detect_encoding(raw)), object_pairs_hook=_unique_json_object,
            parse_constant=_reject_json_constant, parse_float=_finite_json_float,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("configuration_json_invalid") from exc
    if not isinstance(value, dict):
        raise ValueError("configuration_json_object_required")
    return value, raw


def _absolute_runtime_path(value: Any, *, directory: bool = False) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("runtime_path_invalid")
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("runtime_path_must_be_absolute")
    try:
        info = path.lstat()
    except FileNotFoundError:
        if directory or not path.parent.is_dir():
            raise ValueError("runtime_path_missing")
        return path
    if stat.S_ISLNK(info.st_mode):
        raise ValueError("runtime_path_symlink_denied")
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("runtime_directory_required")
    elif not stat.S_ISREG(info.st_mode):
        raise ValueError("runtime_file_type_invalid")
    if stat.S_IMODE(info.st_mode) & 0o022:
        raise ValueError("runtime_path_writable_by_group_or_other")
    return path


def load_reviewed_risk_provider(config_path: str | Path | None = None):
    """Load a server-owned provider only from an explicitly pinned secret file.

    The config file must be an absolute, non-symlink regular file with mode
    0600. All evidence artifacts are separately SHA-256 pinned. Missing or
    invalid configuration disables the endpoint; no defaults or bronze
    records are promoted. This loader does not certify the source evidence.
    """
    if config_path is None:
        config_path = os.environ.get("NEPSE_REVIEWED_RISK_CONFIG")
    if config_path is None or str(config_path).strip() == "":
        return None
    raw_config = _read_regular_file(str(config_path), limit=_MAX_CONFIG_BYTES,
                                    private=True)
    try:
        config = json.loads(
            raw_config.decode("utf-8"), object_pairs_hook=_unique_json_object,
            parse_constant=_reject_json_constant, parse_float=_finite_json_float,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("provider_config_json_invalid") from exc
    if not isinstance(config, dict):
        raise ValueError("provider_config_schema_invalid")
    config_fields = set(config)
    legacy_rotation_schema = config_fields == (_CONFIG_FIELDS | _ROTATION_CONFIG_FIELDS)
    rotation_schema_with_initial_path = config_fields == (
        _CONFIG_FIELDS | _ROTATION_CONFIG_FIELDS | _ROTATION_INITIAL_PATH_FIELDS
    )
    rotation_enabled = legacy_rotation_schema or rotation_schema_with_initial_path
    if config_fields != _CONFIG_FIELDS and not rotation_enabled:
        raise ValueError("provider_config_schema_invalid")
    if type(config.get("schema_version")) is not int or config["schema_version"] != 1:
        raise ValueError("provider_config_schema_version_unsupported")

    manifest_path = _absolute_runtime_path(config["manifest_path"])
    database_path = _absolute_runtime_path(config["database_path"])
    capture_root = _absolute_runtime_path(config["capture_root"], directory=True)
    registry_path = _absolute_runtime_path(config["registry_path"])
    ledger_path = _absolute_runtime_path(config["ledger_path"])
    attestations_path = _absolute_runtime_path(config["attestations_path"])
    session_calendar_path = _absolute_runtime_path(config["session_calendar_path"])

    # Verify all deployment pins before making the provider reachable.
    _read_pinned_json(str(manifest_path), config["manifest_sha256"],
                      limit=_MAX_MANIFEST_BYTES)
    registry, _ = _read_pinned_json(
        str(registry_path), config["registry_file_sha256"], limit=_MAX_REGISTRY_BYTES)
    from .source_trust_registry import verify_source_registry
    if not verify_source_registry(registry, config["registry_sha256"]):
        raise ValueError("provider_registry_invalid")
    ledger_bytes = None
    if rotation_enabled:
        # Rotation artifacts are immutable direct children of one private,
        # canonical directory. No manifest-supplied path is ever trusted.
        rotation_root = _absolute_runtime_path(config["rotation_root"], directory=True)
        if (rotation_root != rotation_root.resolve(strict=True)
                or stat.S_IMODE(rotation_root.stat().st_mode) & 0o077):
            raise ValueError("provider_rotation_root_not_canonical_or_private")
        rotation_manifest_path = _absolute_runtime_path(config["rotation_manifest_path"])
        if rotation_manifest_path.parent != rotation_root:
            raise ValueError("provider_rotation_manifest_path_outside_root")
        rotation_manifest_bytes = _read_regular_file(
            str(rotation_manifest_path), limit=256 * 1024, private=True,
        )
        rotation_manifest_sha256 = config["rotation_manifest_sha256"]
        generation = config["rotation_generation"]
        previous_digest = config["rotation_previous_manifest_sha256"]
        if type(generation) is not int or generation < 1:
            raise ValueError("provider_rotation_generation_invalid")
        if previous_digest is not None and (
            not isinstance(previous_digest, str) or not _SHA256.fullmatch(previous_digest)
        ):
            raise ValueError("provider_rotation_previous_digest_invalid")
        if (generation == 1) != (previous_digest is None):
            raise ValueError("provider_rotation_generation_link_invalid")
        if rotation_schema_with_initial_path:
            # The initial ledger is a retry alias, not a startup dependency:
            # after handoff its directory may legitimately be retired. Validate
            # only the stored path syntax and digest here; append-time alias use
            # still checks file type and exact bytes before accepting a retry.
            initial_ledger_path = config["rotation_initial_ledger_path"]
            if (not isinstance(initial_ledger_path, str) or not initial_ledger_path
                    or not Path(initial_ledger_path).is_absolute()
                    or ".." in Path(initial_ledger_path).parts
                    or "\\x00" in initial_ledger_path):
                raise ValueError("provider_rotation_initial_ledger_path_invalid")
            initial_ledger_sha256 = config["rotation_initial_ledger_sha256"]
            if not isinstance(initial_ledger_sha256, str) or not _SHA256.fullmatch(initial_ledger_sha256):
                raise ValueError("provider_rotation_initial_ledger_pin_invalid")
        encoded_rotation_keys = config["rotation_signer_keys_b64"]
        if not isinstance(encoded_rotation_keys, dict) or not encoded_rotation_keys:
            raise ValueError("provider_rotation_signer_keys_invalid")
        rotation_keys = {}
        for signer, encoded in encoded_rotation_keys.items():
            if not isinstance(signer, str) or not signer.strip() or not isinstance(encoded, str):
                raise ValueError("provider_rotation_signer_keys_invalid")
            try:
                key = base64.b64decode(encoded, validate=True)
            except (ValueError, base64.binascii.Error) as exc:
                raise ValueError("provider_rotation_signer_keys_invalid") from exc
            if len(key) < 32:
                raise ValueError("provider_rotation_signing_key_too_short")
            rotation_keys[signer] = key
        from .promotion_ledger_checkpoint import verify_rotation_artifacts
        # Parse only after the manifest digest and HMAC have been checked by
        # the artifact verifier. Names are constrained basenames, then joined
        # beneath the already-canonical root.
        import json as _rotation_json
        try:
            manifest_preview = _rotation_json.loads(rotation_manifest_bytes.decode("utf-8"))
            archive_name = manifest_preview["archive_name"]
            checkpoint_name = manifest_preview["checkpoint_name"]
        except (UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
            raise ValueError("provider_rotation_manifest_invalid") from exc
        if (not isinstance(archive_name, str) or not isinstance(checkpoint_name, str)
                or Path(archive_name).name != archive_name
                or Path(checkpoint_name).name != checkpoint_name
                or archive_name == checkpoint_name
                or rotation_manifest_path.name in {archive_name, checkpoint_name}):
            raise ValueError("provider_rotation_artifact_name_invalid")
        archive_path = rotation_root / archive_name
        checkpoint_path = rotation_root / checkpoint_name
        if ledger_path != checkpoint_path:
            raise ValueError("provider_rotation_ledger_path_mismatch")
        for artifact_path in (archive_path, checkpoint_path):
            if artifact_path.parent != rotation_root:
                raise ValueError("provider_rotation_artifact_path_outside_root")
            if artifact_path.resolve(strict=True) != artifact_path:
                raise ValueError("provider_rotation_artifact_not_canonical")
        archive_bytes = _read_regular_file(
            str(archive_path), limit=_MAX_LEDGER_BYTES, private=True,
        )
        ledger_bytes = _read_regular_file(
            str(checkpoint_path), limit=_MAX_LEDGER_BYTES, private=True,
        )
        verified_rotation = verify_rotation_artifacts(
            rotation_manifest_bytes, archive_bytes, ledger_bytes,
            trusted_manifest_sha256=rotation_manifest_sha256,
            signer_keys=rotation_keys,
            expected_generation=generation,
            expected_previous_manifest_sha256=previous_digest,
        )
        if verified_rotation is None:
            raise ValueError("provider_rotation_artifacts_invalid")
        if (config["ledger_sha256"] != verified_rotation["checkpoint_sha256"]
                or config["ledger_head"] != verified_rotation["checkpoint_head"]):
            raise ValueError("provider_rotation_ledger_pin_mismatch")
    if ledger_bytes is None:
        ledger_bytes = _read_regular_file(str(ledger_path), limit=_MAX_LEDGER_BYTES)
    if (not isinstance(config["ledger_sha256"], str)
            or not _SHA256.fullmatch(config["ledger_sha256"])
            or hashlib.sha256(ledger_bytes).hexdigest() != config["ledger_sha256"]
            or not isinstance(config["ledger_head"], str)
            or not _SHA256.fullmatch(config["ledger_head"])):
        raise ValueError("provider_ledger_pin_invalid")
    from .reviewed_capture_verification import load_verified_ledger_snapshot
    load_verified_ledger_snapshot(
        ledger_path, trusted_ledger_sha256=config["ledger_sha256"],
        trusted_ledger_head=config["ledger_head"], snapshot_bytes=ledger_bytes,
    )
    attestations, _ = _read_pinned_json(
        str(attestations_path), config["attestations_sha256"],
        limit=_MAX_ATTESTATIONS_BYTES)
    calendar_bytes = _read_regular_file(
        str(session_calendar_path), limit=_MAX_SESSION_CALENDAR_BYTES)
    if (not isinstance(config["session_calendar_sha256"], str)
            or not _SHA256.fullmatch(config["session_calendar_sha256"])
            or hashlib.sha256(calendar_bytes).hexdigest() != config["session_calendar_sha256"]):
        raise ValueError("provider_session_calendar_digest_mismatch")
    from .session_calendar import load_calendar_bytes
    # Parse the exact immutable byte buffer whose digest was just verified;
    # never reopen the path and accidentally consume a replacement file.
    session_calendar = load_calendar_bytes(calendar_bytes)
    if not attestations or any(not _SHA256.fullmatch(record_id) or not isinstance(item, dict)
           or not isinstance(item.get("decision_id"), str)
           or not item["decision_id"].strip()
           or not isinstance(item.get("validation"), dict)
           for record_id, item in attestations.items()):
        raise ValueError("provider_attestations_invalid")
    encoded_keys = config["reviewer_keys_b64"]
    if not isinstance(encoded_keys, dict) or not encoded_keys:
        raise ValueError("provider_reviewer_keys_invalid")
    reviewer_keys = {}
    for reviewer, encoded in encoded_keys.items():
        if not isinstance(reviewer, str) or not reviewer.strip() or not isinstance(encoded, str):
            raise ValueError("provider_reviewer_keys_invalid")
        try:
            key = base64.b64decode(encoded, validate=True)
        except (ValueError, base64.binascii.Error) as exc:
            raise ValueError("provider_reviewer_keys_invalid") from exc
        if len(key) < 32:
            raise ValueError("provider_reviewer_key_too_short")
        reviewer_keys[reviewer] = key

    return ReviewedRiskProvider(
        manifest_path=manifest_path,
        manifest_sha256=config["manifest_sha256"],
        database_path=database_path,
        capture_root=capture_root,
        registry=registry,
        registry_sha256=config["registry_sha256"],
        ledger_path=ledger_path,
        ledger_head=config["ledger_head"],
        ledger_sha256=config["ledger_sha256"],
        reviewer_keys=reviewer_keys,
        attestations=attestations,
        session_calendar=session_calendar,
    )

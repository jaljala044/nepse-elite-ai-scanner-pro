"""Crash-safe, immutable promotion-ledger rotation."""
from __future__ import annotations

import base64
import fcntl
import hashlib
import json
import os
import secrets
import stat
from pathlib import Path
from typing import Callable

from .promotion_ledger_checkpoint import (
    build_rollback_compatible_checkpoint,
    build_signed_rotation_manifest,
    verify_rotation_artifacts,
)
from .reviewed_risk_provider import (
    _read_regular_file,
    _unique_json_object,
    load_reviewed_risk_provider,
)
from .source_trust_registry import (
    MAX_PROMOTION_LEDGER_BYTES, _event_hash, verify_promotion_ledger_text,
)

MAX_ROTATION_HISTORY_GENERATIONS = 1024
MAX_ROTATION_HISTORY_BYTES = 512 * 1024 * 1024


def _retry_body(body: dict) -> dict:
    result = {
        key: value for key, value in body.items()
        if key not in {"previous_event_sha256", "event_sha256"}
    }
    original_action = result.get("checkpoint_original_action")
    if original_action is not None:
        result["action"] = (
            "revoke" if original_action in {"reject", "revoke"}
            else original_action
        )
        result["accepted"] = result.get("checkpoint_original_accepted")
        if original_action == "reject":
            result.setdefault("decision_action", "reject")
        for key in (
            "checkpoint_original_action", "checkpoint_original_accepted",
            "checkpoint_original_event_sha256", "checkpoint_source_head",
        ):
            result.pop(key, None)
    record_id = result.get("record_id")
    if (result.get("action") == "reject"
            and isinstance(record_id, str) and record_id.strip()):
        result.setdefault("decision_action", "reject")
        result["action"] = "revoke"
    return result


def _append_event_to_bytes(
    source_bytes: bytes, event: dict, historical_event: dict | None = None,
) -> tuple[bytes, bool, dict]:
    """Build one canonical append in memory without mutating the pinned source."""
    if not isinstance(event, dict):
        raise ValueError("invalid_promotion_event")
    decision_id = event.get("decision_id")
    if not isinstance(decision_id, str) or not decision_id.strip():
        raise ValueError("invalid_decision_id")
    try:
        audit = verify_promotion_ledger_text(source_bytes.decode("utf-8"))
    except UnicodeDecodeError as exc:
        raise ValueError("rotation_source_encoding_invalid") from exc
    if not audit["valid"] or audit["warnings"]:
        raise ValueError("rotation_source_ledger_invalid_or_unpinned")

    normalized = {
        key: value for key, value in event.items()
        if key not in {"previous_event_sha256", "event_sha256"}
    }
    record_id = normalized.get("record_id")
    if (normalized.get("action") == "reject"
            and isinstance(record_id, str) and record_id.strip()):
        normalized["decision_action"] = "reject"
        normalized["action"] = "revoke"

    prior_events = list(audit["events"])
    if historical_event is not None:
        prior_events.append(historical_event)
    for prior in prior_events:
        if prior.get("decision_id") == decision_id:
            if _retry_body(prior) == _retry_body(normalized):
                return source_bytes, True, prior
            raise ValueError("decision_id already exists with conflicting event")

    stored = dict(normalized)
    stored["previous_event_sha256"] = audit["last_event_sha256"]
    stored["event_sha256"] = _event_hash(stored)
    line = (json.dumps(stored, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    separator = b"\n" if source_bytes and not source_bytes.endswith(b"\n") else b""
    return source_bytes + separator + line, False, stored


def _find_historical_decision(
    current: dict,
    root: Path,
    signer_keys: dict[str, bytes],
    decision_id: str,
) -> dict | None:
    """Verify the complete manifest chain and locate a decision in any archive."""
    generation = current.get("rotation_generation")
    if type(generation) is not int or generation < 1 or generation > MAX_ROTATION_HISTORY_GENERATIONS:
        raise ValueError("rotation_history_generation_invalid")
    expected_digest = current.get("rotation_manifest_sha256")
    expected_previous = current.get("rotation_previous_manifest_sha256")
    manifest_path = Path(current.get("rotation_manifest_path", ""))
    found = None
    scanned_bytes = 0
    # Index supported manifest names once. Discovery reads are charged to the
    # same cumulative budget as archive/checkpoint verification, and the
    # indexed bytes are reused rather than reopened on every predecessor hop.
    manifest_index: dict[str, list[tuple[Path, bytes]]] = {}
    small_file_bytes: dict[Path, bytes] = {}
    scanned_file_count = 0
    for item in root.iterdir():
        if item.parent != root or item.is_symlink():
            continue
        try:
            item_info = item.lstat()
        except FileNotFoundError:
            continue
        # The provider accepts any direct-child manifest basename, including
        # names without a .json suffix. Manifests are capped at 256 KiB, so
        # inspect every small regular file. Cache those exact bytes so archive
        # and checkpoint verification can reuse discovery reads rather than
        # reading the same files twice against the cumulative scan budget.
        if not stat.S_ISREG(item_info.st_mode) or item_info.st_size > 256 * 1024:
            continue
        # Unrelated legacy flat ledgers may remain readable at mode 0644.
        # Read candidates without requiring artifact-private mode, then enforce
        # private permissions only after identifying a signed manifest.
        raw = _read_regular_file(str(item), limit=256 * 1024, private=False)
        scanned_bytes += len(raw)
        scanned_file_count += 1
        small_file_bytes[item] = raw
        if scanned_bytes > MAX_ROTATION_HISTORY_BYTES or scanned_file_count > MAX_ROTATION_HISTORY_GENERATIONS * 4:
            raise ValueError("rotation_history_scan_limit_exceeded")
        try:
            preview = json.loads(
                raw.decode("utf-8"), object_pairs_hook=_unique_json_object,
            )
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            continue
        if (not isinstance(preview, dict) or type(preview.get("schema_version")) is not int
                or preview.get("schema_version") != 1
                or not isinstance(preview.get("archive_name"), str)
                or not isinstance(preview.get("checkpoint_name"), str)
                or not isinstance(preview.get("signature"), str)):
            continue
        manifest_index.setdefault(hashlib.sha256(raw).hexdigest(), []).append((item, raw))

    for gen in range(generation, 0, -1):
        matches = manifest_index.get(expected_digest, [])
        if gen == generation:
            matches = [(path, raw) for path, raw in matches if path == manifest_path]
        # Private backup copies may contain the same signed predecessor
        # manifest. They are one logical link only when their exact bytes match.
        unique_bytes = {raw for _, raw in matches}
        if len(unique_bytes) != 1:
            raise ValueError("rotation_history_manifest_link_missing_or_ambiguous")
        manifest_bytes = next(iter(unique_bytes))
        candidate = next(path for path, raw in matches if raw == manifest_bytes)
        for manifest_copy, _ in matches:
            copy_info = manifest_copy.lstat()
            if (stat.S_ISLNK(copy_info.st_mode)
                    or not stat.S_ISREG(copy_info.st_mode)
                    or stat.S_IMODE(copy_info.st_mode) & 0o077):
                raise ValueError("rotation_history_manifest_permissions_invalid")
        if hashlib.sha256(manifest_bytes).hexdigest() != expected_digest:
            raise ValueError("rotation_history_manifest_digest_mismatch")
        try:
            manifest = json.loads(
                manifest_bytes.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
            )
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            raise ValueError("rotation_history_manifest_invalid") from exc
        if not isinstance(manifest, dict):
            raise ValueError("rotation_history_manifest_invalid")
        previous_digest = manifest.get("previous_manifest_sha256")
        if gen == generation and previous_digest != expected_previous:
            raise ValueError("rotation_history_current_link_mismatch")
        archive_name = manifest.get("archive_name")
        checkpoint_name = manifest.get("checkpoint_name")
        if (not isinstance(archive_name, str) or Path(archive_name).name != archive_name
                or not isinstance(checkpoint_name, str)
                or Path(checkpoint_name).name != checkpoint_name):
            raise ValueError("rotation_history_artifact_name_invalid")
        archive_path = root / archive_name
        checkpoint_path = root / checkpoint_name
        archive_bytes = small_file_bytes.get(archive_path)
        if archive_bytes is None:
            archive_bytes = _read_regular_file(
                str(archive_path), limit=MAX_PROMOTION_LEDGER_BYTES, private=True,
            )
            scanned_bytes += len(archive_bytes)
        else:
            archive_info = archive_path.lstat()
            if (stat.S_ISLNK(archive_info.st_mode)
                    or not stat.S_ISREG(archive_info.st_mode)
                    or stat.S_IMODE(archive_info.st_mode) & 0o077):
                raise ValueError("rotation_history_artifact_permissions_invalid")
        checkpoint_bytes = small_file_bytes.get(checkpoint_path)
        if checkpoint_bytes is None:
            checkpoint_bytes = _read_regular_file(
                str(checkpoint_path), limit=MAX_PROMOTION_LEDGER_BYTES, private=True,
            )
            scanned_bytes += len(checkpoint_bytes)
        else:
            checkpoint_info = checkpoint_path.lstat()
            if (stat.S_ISLNK(checkpoint_info.st_mode)
                    or not stat.S_ISREG(checkpoint_info.st_mode)
                    or stat.S_IMODE(checkpoint_info.st_mode) & 0o077):
                raise ValueError("rotation_history_artifact_permissions_invalid")
        if scanned_bytes > MAX_ROTATION_HISTORY_BYTES:
            raise ValueError("rotation_history_scan_limit_exceeded")
        verified = verify_rotation_artifacts(
            manifest_bytes, archive_bytes, checkpoint_bytes,
            trusted_manifest_sha256=expected_digest,
            signer_keys=signer_keys,
            expected_generation=gen,
            expected_previous_manifest_sha256=previous_digest,
        )
        if verified is None:
            raise ValueError("rotation_history_artifact_verification_failed")
        archive_audit = verify_promotion_ledger_text(archive_bytes.decode("utf-8"))
        for event in archive_audit["events"]:
            if event.get("decision_id") == decision_id:
                if found is not None and _retry_body(found) != _retry_body(event):
                    raise ValueError("rotation_history_decision_id_conflict")
                # Continue toward generation one so the original event body
                # wins over later checkpoint projections of that same event.
                found = event
        if gen == 1:
            if previous_digest is not None:
                raise ValueError("rotation_history_generation_one_link_invalid")
            break
        if not isinstance(previous_digest, str) or len(previous_digest) != 64:
            raise ValueError("rotation_history_previous_manifest_missing")
        expected_digest = previous_digest
    return found


def _write_all(fd: int, payload: bytes) -> None:
    offset = 0
    while offset < len(payload):
        count = os.write(fd, payload[offset:])
        if count <= 0:
            raise OSError("rotation_write_made_no_progress")
        offset += count


def _write_immutable_at(root_fd: int, name: str, payload: bytes) -> None:
    """Publish complete immutable bytes atomically from a private staging directory."""
    staging_name = ".rotation-tmp"
    try:
        os.mkdir(staging_name, 0o700, dir_fd=root_fd)
    except FileExistsError:
        pass
    else:
        # Persist the staging-directory entry before relying on it for recovery.
        os.fsync(root_fd)
    staging_fd = os.open(
        staging_name, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_NOFOLLOW", 0), dir_fd=root_fd,
    )
    try:
        staging_info = os.fstat(staging_fd)
        if (not stat.S_ISDIR(staging_info.st_mode)
                or stat.S_IMODE(staging_info.st_mode) & 0o077):
            raise ValueError("rotation_staging_directory_invalid")
        temp_name = f"{name}.{secrets.token_hex(12)}.tmp"
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        fd = None
        created_temp = False
        try:
            fd = os.open(temp_name, flags, 0o600, dir_fd=staging_fd)
            created_temp = True
            try:
                _write_all(fd, payload)
                os.fchmod(fd, 0o400)
                os.fsync(fd)
            finally:
                os.close(fd)
                fd = None

            try:
                # Hard-link publication is atomic and create-only. Staging and
                # final directories share the same rotation-root filesystem.
                os.link(
                    temp_name, name, src_dir_fd=staging_fd, dst_dir_fd=root_fd,
                    follow_symlinks=False,
                )
                # The file data is fsynced above; persist the final directory
                # entry before reporting successful immutable publication.
                os.fsync(root_fd)
            except FileExistsError:
                existing_fd = os.open(
                    name, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0), dir_fd=root_fd,
                )
                try:
                    info = os.fstat(existing_fd)
                    if (not stat.S_ISREG(info.st_mode) or info.st_size != len(payload)
                            or stat.S_IMODE(info.st_mode) & 0o077):
                        raise ValueError("rotation_existing_artifact_conflict")
                    chunks = []
                    while True:
                        chunk = os.read(existing_fd, 65536)
                        if not chunk:
                            break
                        chunks.append(chunk)
                    if b"".join(chunks) != payload:
                        raise ValueError("rotation_existing_artifact_conflict")
                    os.fsync(existing_fd)
                    # An identical retry may be recovering a publication whose
                    # directory entry was not durable before a prior crash.
                    os.fsync(root_fd)
                finally:
                    os.close(existing_fd)
        finally:
            # Includes failures during open/write/chmod/fsync/link. A hard
            # process stop leaves only an orphan under .rotation-tmp, which
            # history discovery deliberately excludes from signed artifacts.
            if fd is not None:
                os.close(fd)
            if created_temp:
                try:
                    os.unlink(temp_name, dir_fd=staging_fd)
                except FileNotFoundError:
                    pass
                else:
                    os.fsync(staging_fd)
    finally:
        os.close(staging_fd)


def _validate_candidate_config(config_path: Path, config_bytes: bytes) -> None:
    """Load the exact proposed provider config before replacing the active pin."""
    parent = config_path.parent
    if parent.resolve(strict=True) != parent:
        raise ValueError("rotation_config_parent_not_canonical")
    directory_fd = os.open(
        str(parent), os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_NOFOLLOW", 0),
    )
    temp_name = f".{config_path.name}.candidate-{secrets.token_hex(12)}.tmp"
    fd = None
    try:
        fd = os.open(
            temp_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL
            | getattr(os, "O_NOFOLLOW", 0), 0o600, dir_fd=directory_fd,
        )
        _write_all(fd, config_bytes)
        os.fchmod(fd, 0o600)
        os.fsync(fd)
        os.close(fd)
        fd = None
        candidate_path = parent / temp_name
        if load_reviewed_risk_provider(candidate_path) is None:
            raise ValueError("rotation_candidate_provider_validation_failed")
    finally:
        try:
            if fd is not None:
                os.close(fd)
            try:
                os.unlink(temp_name, dir_fd=directory_fd)
            except FileNotFoundError:
                pass
            else:
                os.fsync(directory_fd)
        finally:
            os.close(directory_fd)


def _fsync_config_directory(config_path: Path) -> None:
    parent = config_path.parent
    if parent.resolve(strict=True) != parent:
        raise ValueError("rotation_config_parent_not_canonical")
    directory_fd = os.open(
        str(parent), os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_NOFOLLOW", 0),
    )
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def _atomic_replace_config(config_path: Path, config_bytes: bytes,
                           expected_config_bytes: bytes,
                           failure_hook: Callable[[str], None] | None) -> None:
    parent = config_path.parent
    if parent.resolve(strict=True) != parent:
        raise ValueError("rotation_config_parent_not_canonical")
    directory_fd = os.open(
        str(parent), os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_NOFOLLOW", 0),
    )
    temp_name = f".{config_path.name}.rotation-{secrets.token_hex(12)}.tmp"
    fd = None
    try:
        fd = os.open(
            temp_name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
            0o600, dir_fd=directory_fd,
        )
        _write_all(fd, config_bytes)
        os.fsync(fd)
        if failure_hook:
            failure_hook("config_temp_fsync")
        os.close(fd)
        fd = None
        current_fd = os.open(
            config_path.name,
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0),
            dir_fd=directory_fd,
        )
        try:
            current_stat = os.fstat(current_fd)
            if (not stat.S_ISREG(current_stat.st_mode)
                    or stat.S_IMODE(current_stat.st_mode) & 0o077):
                raise ValueError("rotation_config_changed_type_or_permissions")
            current_bytes = bytearray()
            while True:
                chunk = os.read(current_fd, 65536)
                if not chunk:
                    break
                current_bytes.extend(chunk)
                if len(current_bytes) > 1024 * 1024:
                    raise ValueError("rotation_config_changed_size")
            if bytes(current_bytes) != expected_config_bytes:
                raise ValueError("rotation_config_changed_before_atomic_pin")
        finally:
            os.close(current_fd)
        os.replace(
            temp_name, config_path.name,
            src_dir_fd=directory_fd, dst_dir_fd=directory_fd,
        )
        # Make the pin rename durable before exposing the post-replacement
        # crash boundary to failure-injection tests.
        os.fsync(directory_fd)
        if failure_hook:
            failure_hook("config_atomic_replace")
    finally:
        try:
            if fd is not None:
                os.close(fd)
            try:
                os.unlink(temp_name, dir_fd=directory_fd)
            except FileNotFoundError:
                pass
        finally:
            os.close(directory_fd)


def _assert_history_budget(root: Path, additions: list[dict]) -> None:
    """Budget new bytes while allowing exact, immutable pre-pin retry reuse."""
    proposed: dict[str, bytes] = {}
    for generation in additions:
        for name_key, bytes_key in (
            ("archive_name", "archive_bytes"),
            ("checkpoint_name", "checkpoint_bytes"),
            ("manifest_name", "manifest_bytes"),
        ):
            name, payload = generation[name_key], generation[bytes_key]
            if name in proposed and proposed[name] != payload:
                raise ValueError("rotation_retry_artifact_name_conflict")
            proposed[name] = payload

    total = 0
    # Continuation discovery scans every direct-child regular file up to the
    # manifest-size bound, not only files with our artifact prefixes. Count
    # that exact inventory here so publication cannot pin a generation whose
    # next retry will fail because unrelated/orphan small files exhaust the
    # discovery count or byte ceiling.
    discovery_scan_bytes = 0
    discovery_scan_files = 0
    small_artifact_bytes = 0
    for item in root.iterdir():
        if item.name.endswith(".rotation.lock") or item.is_symlink():
            continue
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISREG(info.st_mode) and info.st_size <= 256 * 1024:
            if stat.S_IMODE(info.st_mode) & 0o077:
                raise ValueError("configuration_file_permissions_invalid")
            discovery_scan_bytes += info.st_size
            discovery_scan_files += 1

    for name, payload in proposed.items():
        path = root / name
        try:
            info = path.lstat()
        except FileNotFoundError:
            total += len(payload)
            if len(payload) <= 256 * 1024:
                discovery_scan_bytes += len(payload)
                discovery_scan_files += 1
                small_artifact_bytes += len(payload)
            continue
        if (stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode)
                or stat.S_IMODE(info.st_mode) & 0o077):
            raise ValueError("rotation_history_artifact_type_invalid")
        existing = _read_regular_file(str(path), limit=len(payload), private=True)
        if existing != payload:
            raise ValueError("rotation_retry_artifact_content_conflict")
        # Count an existing exact artifact once, but do not charge the proposed
        # payload a second time. It will be skipped in the inventory below.
        total += info.st_size

    for item in root.iterdir():
        if not item.name.startswith(("archive-", "checkpoint-", "manifest-")):
            continue
        info = item.lstat()
        if (stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode)
                or stat.S_IMODE(info.st_mode) & 0o077):
            raise ValueError("rotation_history_artifact_type_invalid")
        if item.name not in proposed:
            total += info.st_size
        if info.st_size <= 256 * 1024:
            small_artifact_bytes += info.st_size
        if total > MAX_ROTATION_HISTORY_BYTES:
            raise ValueError("rotation_history_byte_budget_exhausted")
    if total > MAX_ROTATION_HISTORY_BYTES:
        raise ValueError("rotation_history_byte_budget_exhausted")
    # The retained-artifact budget includes large archived files; add only
    # non-artifact small files to that total to conservatively bound the next
    # chain traversal without double-counting small manifests/checkpoints.
    effective_scan_bytes = total + discovery_scan_bytes - small_artifact_bytes
    if (effective_scan_bytes > MAX_ROTATION_HISTORY_BYTES
            or discovery_scan_files > MAX_ROTATION_HISTORY_GENERATIONS * 3):
        raise ValueError("rotation_history_scan_limit_exceeded")


def rotate_promotion_ledger(
    config_path: str | Path,
    *,
    rotation_root: str | Path,
    signer_id: str,
    signing_key: bytes,
    writers_quiesced: bool = False,
    append_event: dict | None = None,
    failure_hook: Callable[[str], None] | None = None,
) -> dict:
    """Publish a generation (or compact-plus-append pair) and atomically pin it.

    failure_hook is for deterministic crash-boundary tests. Before config
    replacement, the old config remains authoritative and artifacts are
    harmless immutable orphans. After replacement, startup validates all pins.
    """
    # A one-time maintenance rotation requires an explicit quiescence
    # attestation. A continuation append is serialized by the same stable
    # sidecar lock used by every supported writer and does not require stopping
    # cooperating writers.
    if append_event is None and writers_quiesced is not True:
        raise ValueError("rotation_requires_all_ledger_writers_quiesced")
    if append_event is not None:
        if not isinstance(append_event, dict):
            raise ValueError("invalid_promotion_event")
        decision_id = append_event.get("decision_id")
        if not isinstance(decision_id, str) or not decision_id.strip():
            raise ValueError("invalid_decision_id")
    config = Path(config_path)
    root = Path(rotation_root)
    if not config.is_absolute() or not root.is_absolute():
        raise ValueError("rotation_paths_must_be_absolute")
    if config.is_symlink() or not config.is_file():
        raise ValueError("rotation_config_must_be_regular_file")
    if config.resolve(strict=True) != config:
        raise ValueError("rotation_config_must_be_canonical_file")
    if stat.S_IMODE(config.stat().st_mode) & 0o077:
        raise ValueError("rotation_config_must_be_private")
    if root.resolve(strict=True) != root or not root.is_dir():
        raise ValueError("rotation_root_must_be_canonical_directory")
    if stat.S_IMODE(root.stat().st_mode) & 0o077:
        raise ValueError("rotation_root_must_be_private")
    try:
        config.resolve(strict=True).relative_to(root)
    except ValueError:
        pass
    else:
        raise ValueError("rotation_config_must_be_outside_rotation_root")
    if type(signing_key) is not bytes or len(signing_key) < 32:
        raise ValueError("rotation_signing_key_invalid")
    if not isinstance(signer_id, str) or not signer_id.strip() or len(signer_id) > 128:
        raise ValueError("rotation_signer_id_invalid")

    config_snapshot = _read_regular_file(str(config), limit=1024 * 1024, private=True)
    try:
        initial = json.loads(config_snapshot.decode("utf-8"),
                             object_pairs_hook=_unique_json_object)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError("rotation_provider_config_invalid") from exc
    if not isinstance(initial, dict) or not isinstance(initial.get("ledger_path"), str):
        raise ValueError("rotation_provider_config_invalid")
    ledger_path = Path(initial["ledger_path"])
    if not ledger_path.is_absolute() or ledger_path.is_symlink():
        raise ValueError("rotation_ledger_path_invalid")

    # Stable sidecar lock is shared with append_promotion_event. Locking only
    # the replaceable ledger inode would allow stale-descriptor writer races.
    # The provider config path remains stable when each ledger generation is
    # replaced. A lock derived from the replaceable ledger path would split
    # cooperating rotators across generations.
    lock_path = config.with_name(config.name + ".rotation.lock")
    lock_fd = os.open(
        str(lock_path),
        os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0),
        0o600,
    )
    lock_info = os.fstat(lock_fd)
    if (not stat.S_ISREG(lock_info.st_mode)
            or stat.S_IMODE(lock_info.st_mode) & 0o077):
        os.close(lock_fd)
        raise ValueError("rotation_lock_must_be_private_empty_regular_file")
    ledger_fd = None
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        ledger_fd = os.open(
            str(ledger_path),
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0),
        )
        ledger_info = os.fstat(ledger_fd)
        if not stat.S_ISREG(ledger_info.st_mode):
            raise ValueError("rotation_ledger_must_be_regular_file")
        lock_info = os.fstat(lock_fd)
        if (lock_info.st_dev, lock_info.st_ino) == (ledger_info.st_dev, ledger_info.st_ino):
            raise ValueError("rotation_config_lock_aliases_ledger")
        if lock_info.st_size != 0:
            raise ValueError("rotation_lock_must_be_private_empty_regular_file")
        # Also acquire the replaceable inode lock for compatibility with
        # pre-sidecar appenders during the maintenance/quiescence window.
        fcntl.flock(ledger_fd, fcntl.LOCK_EX)
        current_config_bytes = _read_regular_file(
            str(config), limit=1024 * 1024, private=True,
        )
        if current_config_bytes != config_snapshot:
            raise ValueError("rotation_provider_config_changed_during_lock")
        provider = load_reviewed_risk_provider(config)
        if provider is None:
            raise ValueError("rotation_provider_not_installed")
        current = json.loads(
            current_config_bytes.decode("utf-8"),
            object_pairs_hook=_unique_json_object,
        )
        ledger_path = Path(current["ledger_path"])
        if config.with_name(config.name + ".rotation.lock") != lock_path:
            raise ValueError("rotation_config_lock_path_changed")
        source_bytes = _read_regular_file(
            str(ledger_path), limit=MAX_PROMOTION_LEDGER_BYTES,
        )
        if hashlib.sha256(source_bytes).hexdigest() != current["ledger_sha256"]:
            raise ValueError("rotation_source_digest_pin_mismatch")
        source_audit = verify_promotion_ledger_text(source_bytes.decode("utf-8"))
        if (not source_audit["valid"] or source_audit["warnings"]
                or source_audit["last_event_sha256"] != current["ledger_head"]):
            raise ValueError("rotation_source_ledger_invalid_or_unpinned")

        if "rotation_generation" in current:
            if Path(current["rotation_root"]) != root:
                raise ValueError("rotation_root_changed_between_generations")
            generation = current["rotation_generation"] + 1
            previous_digest = current["rotation_manifest_sha256"]
            signer_keys = dict(current["rotation_signer_keys_b64"])
            if signer_id in signer_keys:
                try:
                    prior_key = base64.b64decode(signer_keys[signer_id], validate=True)
                except (ValueError, base64.binascii.Error) as exc:
                    raise ValueError("rotation_history_signer_keys_invalid") from exc
                if prior_key != signing_key:
                    raise ValueError("rotation_signer_id_key_change_requires_new_id")
            signer_keys[signer_id] = base64.b64encode(signing_key).decode("ascii")
        else:
            generation = 1
            previous_digest = None
            signer_keys = {signer_id: base64.b64encode(signing_key).decode("ascii")}

        appended_event = None
        if append_event is not None:
            historical_event = None
            if "rotation_generation" in current:
                signer_keys_decoded = {}
                for signer, encoded in current["rotation_signer_keys_b64"].items():
                    try:
                        signer_keys_decoded[signer] = base64.b64decode(encoded, validate=True)
                    except (ValueError, base64.binascii.Error) as exc:
                        raise ValueError("rotation_history_signer_keys_invalid") from exc
                signer_keys_decoded[signer_id] = signing_key
                historical_event = _find_historical_decision(
                    current, root, signer_keys_decoded, append_event.get("decision_id"),
                )
            source_bytes, was_idempotent, appended_event = _append_event_to_bytes(
                source_bytes, append_event, historical_event,
            )
            if was_idempotent:
                # The previous call may have renamed the pin but failed while
                # syncing its parent directory. Retry that durability barrier
                # before acknowledging the already-visible generation.
                _fsync_config_directory(config)
                return {
                    "idempotent": True,
                    "event": appended_event,
                    "generation": current.get("rotation_generation", 0),
                    "ledger_path": str(ledger_path),
                    "ledger_head": current["ledger_head"],
                    "ledger_sha256": current["ledger_sha256"],
                }
            source_audit = verify_promotion_ledger_text(source_bytes.decode("utf-8"))

        def prepare_generation(archive_bytes: bytes, gen: int,
                               prior_manifest_digest: str | None) -> dict:
            archive_audit = verify_promotion_ledger_text(archive_bytes.decode("utf-8"))
            if not archive_audit["valid"] or archive_audit["warnings"]:
                raise ValueError("rotation_source_ledger_invalid_or_unpinned")
            checkpoint = build_rollback_compatible_checkpoint(
                archive_bytes, expected_source_head=archive_audit["last_event_sha256"],
            )
            checkpoint_audit = verify_promotion_ledger_text(checkpoint.decode("utf-8"))
            if not checkpoint_audit["valid"] or checkpoint_audit["warnings"]:
                raise ValueError("rotation_checkpoint_self_verification_failed")
            # Content-derived names make a retry after a pre-pin crash
            # converge on the same immutable artifact set.
            suffix = hashlib.sha256(
                archive_bytes + b"\\0" + checkpoint
            ).hexdigest()[:16]
            archive_name = f"archive-g{gen}-{suffix}.jsonl"
            checkpoint_name = f"checkpoint-g{gen}-{suffix}.jsonl"
            manifest_name = f"manifest-g{gen}-{suffix}.json"
            manifest = build_signed_rotation_manifest(
                generation=gen,
                archive_name=archive_name,
                archive_bytes=archive_bytes,
                source_head=archive_audit["last_event_sha256"],
                checkpoint_name=checkpoint_name,
                checkpoint_bytes=checkpoint,
                checkpoint_head=checkpoint_audit["last_event_sha256"],
                previous_manifest_sha256=prior_manifest_digest,
                signer_id=signer_id,
                signing_key=signing_key,
            )
            if len(manifest) > 256 * 1024:
                raise ValueError("rotation_manifest_size_limit_exceeded")
            return {
                "generation": gen,
                "archive_name": archive_name,
                "archive_path": str(root / archive_name),
                "archive_bytes": archive_bytes,
                "checkpoint_name": checkpoint_name,
                "checkpoint_path": str(root / checkpoint_name),
                "checkpoint_bytes": checkpoint,
                "checkpoint_head": checkpoint_audit["last_event_sha256"],
                "checkpoint_sha256": hashlib.sha256(checkpoint).hexdigest(),
                "manifest_name": manifest_name,
                "manifest_path": str(root / manifest_name),
                "manifest_bytes": manifest,
                "manifest_sha256": hashlib.sha256(manifest).hexdigest(),
            }

        def write_generation(prepared: dict, prefix: str = "") -> None:
            root_fd = os.open(
                str(root), os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
                | getattr(os, "O_NOFOLLOW", 0),
            )
            try:
                _write_immutable_at(root_fd, prepared["archive_name"], prepared["archive_bytes"])
                if failure_hook:
                    failure_hook(prefix + "archive_fsync")
                _write_immutable_at(root_fd, prepared["checkpoint_name"], prepared["checkpoint_bytes"])
                if failure_hook:
                    failure_hook(prefix + "checkpoint_fsync")
                _write_immutable_at(root_fd, prepared["manifest_name"], prepared["manifest_bytes"])
                if failure_hook:
                    failure_hook(prefix + "manifest_fsync")
                os.fsync(root_fd)
                if failure_hook:
                    failure_hook(prefix + "artifact_directory_fsync")
            finally:
                os.close(root_fd)

        intermediate = None
        if append_event is not None and len(source_bytes) > MAX_PROMOTION_LEDGER_BYTES:
            if generation + 1 > MAX_ROTATION_HISTORY_GENERATIONS:
                raise ValueError("rotation_history_generation_budget_exhausted")
            # Prepare both linked generations entirely in memory. Neither is
            # written until the combined history and final config budgets pass.
            original_source = _read_regular_file(
                str(ledger_path), limit=MAX_PROMOTION_LEDGER_BYTES,
            )
            intermediate = prepare_generation(original_source, generation, previous_digest)
            source_bytes, was_idempotent, appended_event = _append_event_to_bytes(
                intermediate["checkpoint_bytes"], append_event,
            )
            if was_idempotent:
                _fsync_config_directory(config)
                return {
                    "idempotent": True, "event": appended_event,
                    "generation": current.get("rotation_generation", 0),
                    "ledger_path": str(ledger_path),
                    "ledger_head": current["ledger_head"],
                    "ledger_sha256": current["ledger_sha256"],
                }
            if len(source_bytes) > MAX_PROMOTION_LEDGER_BYTES:
                raise ValueError("promotion ledger size limit exceeded after checkpoint")
            generation += 1
            previous_digest = intermediate["manifest_sha256"]

        if generation > MAX_ROTATION_HISTORY_GENERATIONS:
            raise ValueError("rotation_history_generation_budget_exhausted")
        published = prepare_generation(source_bytes, generation, previous_digest)
        checkpoint_bytes = published["checkpoint_bytes"]
        manifest_bytes = published["manifest_bytes"]
        archive_name = published["archive_name"]
        checkpoint_name = published["checkpoint_name"]
        manifest_name = published["manifest_name"]
        checkpoint_head = published["checkpoint_head"]
        checkpoint_sha256 = published["checkpoint_sha256"]
        updated = dict(current)
        if "rotation_generation" not in current:
            updated["rotation_initial_ledger_path"] = str(ledger_path)
            updated["rotation_initial_ledger_sha256"] = current["ledger_sha256"]
        updated.update({
            "ledger_path": str(root / checkpoint_name),
            "ledger_head": checkpoint_head,
            "ledger_sha256": checkpoint_sha256,
            "rotation_root": str(root),
            "rotation_manifest_path": str(root / manifest_name),
            "rotation_manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "rotation_generation": generation,
            "rotation_previous_manifest_sha256": previous_digest,
            "rotation_signer_keys_b64": signer_keys,
        })
        updated_bytes = (json.dumps(
            updated, sort_keys=True, separators=(",", ":"),
        ) + "\n").encode("utf-8")
        if len(updated_bytes) > 1024 * 1024:
            raise ValueError("rotation_provider_config_size_limit_exceeded")
        additions = ([intermediate] if intermediate is not None else []) + [published]
        _assert_history_budget(root, additions)
        if intermediate is not None:
            write_generation(intermediate, "intermediate_")
        write_generation(published)
        _validate_candidate_config(config, updated_bytes)
        _atomic_replace_config(
            config, updated_bytes, current_config_bytes, failure_hook,
        )
        load_reviewed_risk_provider(config)
        return {
            "generation": generation,
            "archive_path": str(root / archive_name),
            "checkpoint_path": str(root / checkpoint_name),
            "manifest_path": str(root / manifest_name),
            "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "ledger_head": checkpoint_head,
            "ledger_sha256": checkpoint_sha256,
            "idempotent": False if append_event is not None else None,
            "event": appended_event,
            "intermediate_generation": intermediate["generation"] if intermediate else None,
        }

    finally:
        try:
            if ledger_fd is not None:
                try:
                    fcntl.flock(ledger_fd, fcntl.LOCK_UN)
                finally:
                    os.close(ledger_fd)
        finally:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            finally:
                os.close(lock_fd)


def append_rotated_promotion_event(
    config_path: str | Path,
    event: dict,
    *,
    rotation_root: str | Path,
    signer_id: str,
    signing_key: bytes,
    failure_hook: Callable[[str], None] | None = None,
) -> dict:
    """Append through an immutable continuation generation.

    The sidecar lock serializes all supported writers. Each event is included in
    a newly archived source generation and atomically pinned checkpoint; if the
    current source has no room for the event, a compact generation is published
    first and the event is committed in the following generation.
    """
    for attempt in range(3):
        try:
            return rotate_promotion_ledger(
                config_path,
                rotation_root=rotation_root,
                signer_id=signer_id,
                signing_key=signing_key,
                append_event=event,
                failure_hook=failure_hook,
            )
        except ValueError as exc:
            if str(exc) != "rotation_provider_config_changed_during_lock" or attempt == 2:
                raise
            # Another cooperating writer won the sidecar lock and advanced the
            # config pin. Re-read the current generation and retry the same
            # decision ID; the generation append is idempotent.
    raise RuntimeError("rotation_continuation_retry_exhausted")



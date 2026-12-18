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
)
from .reviewed_risk_provider import (
    _read_regular_file,
    _unique_json_object,
    load_reviewed_risk_provider,
)
from .source_trust_registry import MAX_PROMOTION_LEDGER_BYTES, verify_promotion_ledger_text


def _write_all(fd: int, payload: bytes) -> None:
    offset = 0
    while offset < len(payload):
        count = os.write(fd, payload[offset:])
        if count <= 0:
            raise OSError("rotation_write_made_no_progress")
        offset += count


def _write_immutable_at(root_fd: int, name: str, payload: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(name, flags, 0o600, dir_fd=root_fd)
    try:
        _write_all(fd, payload)
        os.fchmod(fd, 0o400)
        os.fsync(fd)
    finally:
        os.close(fd)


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
        if failure_hook:
            failure_hook("config_atomic_replace")
        os.fsync(directory_fd)
    finally:
        if fd is not None:
            os.close(fd)
        try:
            os.unlink(temp_name, dir_fd=directory_fd)
        except FileNotFoundError:
            pass
        os.close(directory_fd)


def rotate_promotion_ledger(
    config_path: str | Path,
    *,
    rotation_root: str | Path,
    signer_id: str,
    signing_key: bytes,
    writers_quiesced: bool = False,
    failure_hook: Callable[[str], None] | None = None,
) -> dict:
    """Publish one generation, then atomically pin it in provider config.

    failure_hook is for deterministic crash-boundary tests. Before config
    replacement, the old config remains authoritative and artifacts are
    harmless immutable orphans. After replacement, startup validates all pins.
    """
    if writers_quiesced is not True:
        raise ValueError("rotation_requires_all_ledger_writers_quiesced")
    config = Path(config_path)
    root = Path(rotation_root)
    if not config.is_absolute() or not root.is_absolute():
        raise ValueError("rotation_paths_must_be_absolute")
    if config.is_symlink() or not config.is_file():
        raise ValueError("rotation_config_must_be_regular_file")
    if stat.S_IMODE(config.stat().st_mode) & 0o077:
        raise ValueError("rotation_config_must_be_private")
    if root.resolve(strict=True) != root or not root.is_dir():
        raise ValueError("rotation_root_must_be_canonical_directory")
    if stat.S_IMODE(root.stat().st_mode) & 0o077:
        raise ValueError("rotation_root_must_be_private")
    if type(signing_key) is not bytes or len(signing_key) < 32:
        raise ValueError("rotation_signing_key_invalid")
    if not isinstance(signer_id, str) or not signer_id.strip():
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
    lock_path = ledger_path.with_name(ledger_path.name + ".rotation.lock")
    lock_fd = os.open(
        str(lock_path), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0),
        0o600,
    )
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
        if ledger_path.with_name(ledger_path.name + ".rotation.lock") != lock_path:
            raise ValueError("rotation_ledger_path_changed")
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
            signer_keys[signer_id] = base64.b64encode(signing_key).decode("ascii")
        else:
            generation = 1
            previous_digest = None
            signer_keys = {signer_id: base64.b64encode(signing_key).decode("ascii")}

        checkpoint_bytes = build_rollback_compatible_checkpoint(
            source_bytes, expected_source_head=source_audit["last_event_sha256"],
        )
        checkpoint_audit = verify_promotion_ledger_text(checkpoint_bytes.decode("utf-8"))
        if not checkpoint_audit["valid"] or checkpoint_audit["warnings"]:
            raise ValueError("rotation_checkpoint_self_verification_failed")

        suffix = secrets.token_hex(8)
        archive_name = f"archive-g{generation}-{suffix}.jsonl"
        checkpoint_name = f"checkpoint-g{generation}-{suffix}.jsonl"
        manifest_name = f"manifest-g{generation}-{suffix}.json"
        manifest_bytes = build_signed_rotation_manifest(
            generation=generation,
            archive_name=archive_name,
            archive_bytes=source_bytes,
            source_head=source_audit["last_event_sha256"],
            checkpoint_name=checkpoint_name,
            checkpoint_bytes=checkpoint_bytes,
            checkpoint_head=checkpoint_audit["last_event_sha256"],
            previous_manifest_sha256=previous_digest,
            signer_id=signer_id,
            signing_key=signing_key,
        )

        root_fd = os.open(
            str(root), os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
            | getattr(os, "O_NOFOLLOW", 0),
        )
        try:
            _write_immutable_at(root_fd, archive_name, source_bytes)
            if failure_hook:
                failure_hook("archive_fsync")
            _write_immutable_at(root_fd, checkpoint_name, checkpoint_bytes)
            if failure_hook:
                failure_hook("checkpoint_fsync")
            _write_immutable_at(root_fd, manifest_name, manifest_bytes)
            if failure_hook:
                failure_hook("manifest_fsync")
            os.fsync(root_fd)
            if failure_hook:
                failure_hook("artifact_directory_fsync")
        finally:
            os.close(root_fd)

        updated = dict(current)
        updated.update({
            "ledger_path": str(root / checkpoint_name),
            "ledger_head": checkpoint_audit["last_event_sha256"],
            "ledger_sha256": hashlib.sha256(checkpoint_bytes).hexdigest(),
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
            "ledger_head": checkpoint_audit["last_event_sha256"],
            "ledger_sha256": hashlib.sha256(checkpoint_bytes).hexdigest(),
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

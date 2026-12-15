#!/usr/bin/env python3
"""Create a versioned T04 restricted DuckDB overlay with verified rollback."""
from __future__ import annotations

import argparse
import csv
import ctypes
import fcntl
import hashlib
import io
import json
import os
import stat
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import duckdb
from app import restricted_candidate_ingestion as importer

RELEASE = "t04-restricted-successor-2026-12-14-v1"
CORRECTIONS = "owner_approved_floorsheet.csv"
PROVENANCE = "provenance.json"
MANIFEST = "candidate-manifest.json"
CORRECTIONS_SHA = "1512dfe8bb4b1b574ab3a4dedb4bc7282ca4047f786a26110c13a4e6602cefdb"
PROVENANCE_SHA = "81b9672aedd1a38f91292afb6d9da71953b92178ebedc838ea848b03b75f1920"
MANIFEST_SHA = "533d181fb17c5c76d26c906edf4f6227ba185ee009e5e4cf1d03a4fd5b81e0ea"
LEDGER_SHA = "cb77dbfd4538314d587113b014db4a80fbce5992a01853b75b0f2f80c69b6f31"
LEDGER_URL = (
    "https://raw.githubusercontent.com/jaljala044/Nepse-master-data/"
    "49b9e8bf41611386372569fa4f5df5d51050f506/"
    "evidence/canonical_record_certification_2026-12-05a.csv"
)
LEDGER_ROWS = 211311
CORRECTION_ROWS = 590
KEY = ("symbol", "security_id", "trade_date")
MAX_INPUT_BYTES = 64 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def require_digest(path, digest):
    require(importer.sha256_file(path) == digest, f"SHA-256 mismatch: {path}")


def copy_bounded(reader, writer):
    total = 0
    while True:
        chunk = reader.read(min(1024 * 1024, MAX_INPUT_BYTES + 1 - total))
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_INPUT_BYTES:
            raise ValueError(f"Input exceeds {MAX_INPUT_BYTES} byte safety limit")
        writer.write(chunk)


@contextmanager
def open_regular_input(source):
    """Validate the opened descriptor, not a prior observation of its path."""
    require(hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_NONBLOCK"),
            "Safe input opening is unsupported on this platform")
    descriptor = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        require(stat.S_ISREG(os.fstat(descriptor).st_mode),
                f"Input must be a regular non-symlink file: {source}")
        with os.fdopen(descriptor, "rb", closefd=False) as reader:
            yield reader
    finally:
        os.close(descriptor)


def verified_snapshot(reader, target, digest):
    """Return immutable bytes whose digest is checked before any parsing."""
    buffer = io.BytesIO()
    copy_bounded(reader, buffer)
    payload = buffer.getvalue()
    require(hashlib.sha256(payload).hexdigest() == digest, f"SHA-256 mismatch: {target}")
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as writer:
        writer.write(payload)
    target.chmod(0o400)
    return payload


def snapshot_input(source, target, digest):
    with open_regular_input(source) as reader:
        return verified_snapshot(reader, target, digest)


@contextmanager
def publication_lock(destination):
    """Serialize publishers while keeping the release path absent until commit."""
    lock_path = destination.parent / f".{destination.name}.publish.lock"
    require(not lock_path.is_symlink(), f"Publication lock must not be a symlink: {lock_path}")
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(lock_path, flags, 0o600)
    with os.fdopen(descriptor, "r+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def sync_path(path):
    """Flush a regular file or directory; fail closed on unsupported storage."""
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def publish_directory(staged_release, destination):
    """Atomically publish a complete sibling directory without replacing a path."""
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        rename = getattr(libc, "renameatx_np", None)
        if rename is None:
            raise OSError("renameatx_np is required for atomic no-replace publication")
        at_fdcwd, flags = -2, 0x00000004  # AT_FDCWD, RENAME_EXCL
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                           ctypes.c_char_p, ctypes.c_uint]
    elif sys.platform.startswith("linux"):
        rename = getattr(libc, "renameat2", None)
        if rename is None:
            raise OSError("renameat2 is required for atomic no-replace publication")
        at_fdcwd, flags = -100, 0x00000001  # AT_FDCWD, RENAME_NOREPLACE
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                           ctypes.c_char_p, ctypes.c_uint]
    else:
        raise OSError(f"Atomic no-replace directory publication unsupported on {sys.platform}")
    rename.restype = ctypes.c_int
    result = rename(
        at_fdcwd, os.fsencode(staged_release),
        at_fdcwd, os.fsencode(destination), flags,
    )
    if result != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(destination))


def overlay_directory(root):
    matches = [
        file.parent for file in root.rglob(CORRECTIONS)
        if all((file.parent / name).is_file() for name in (PROVENANCE, MANIFEST))
    ]
    require(len(matches) == 1, "Expected one extracted PR #119 overlay containing all three input files")
    return matches[0]


def index(payload, label):
    rows = {}
    with io.TextIOWrapper(io.BytesIO(payload), newline="", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            identity = tuple(row[field] for field in KEY)
            require(all(identity) and identity not in rows, f"Blank or duplicate identity in {label}")
            rows[identity] = row
    return rows


def build_source(source, corrections, ledger, sessions):
    fields = ", ".join(f"{column} VARCHAR" for column in importer.EXPECTED_SOURCE_COLUMNS)
    values = []
    for identity, row in corrections.items():
        symbol, security_id, day = identity
        values.append((
            symbol, security_id, day, None, None, None, row["amount"],
            None, None, row["volume"], None, None, sessions[day]["evidence_sha256"],
            "OWNER_APPROVED_TURNOVER_ONLY", ledger[identity]["ca_clearance"], "NOT_ADMITTED",
        ))
    with duckdb.connect(str(source)) as connection:
        connection.execute(f"CREATE TABLE restricted_candidates ({fields})")
        params = ", ".join("?" for _ in importer.EXPECTED_SOURCE_COLUMNS)
        connection.executemany(f"INSERT INTO restricted_candidates VALUES ({params})", values)


class RollbackProbe(Exception):
    pass


def verify_rollback(source, target, arguments):
    real_insert = importer._insert_rows

    def interrupt(connection, rows):
        inserted = real_insert(connection, rows)
        require(inserted == CORRECTION_ROWS, "Rollback drill did not reach a full transactional insert")
        raise RollbackProbe()

    try:
        with patch.object(importer, "_insert_rows", side_effect=interrupt):
            importer.import_restricted_candidates(source, target, **arguments)
    except RollbackProbe:
        result = importer.integrity_report(target)
        require(result["ok"] and result["batch_count"] == result["rows_on_disk"] == 0,
                "Rollback did not restore an empty test database")
    else:
        raise ValueError("Rollback drill did not interrupt the transaction")


def verify_readback(target, corrections, ledger, sessions, arguments):
    report = importer.integrity_report(target, **arguments)
    require(report["ok"] and importer.admitted_candidates(target) == [],
            "Persisted restricted integrity or admission check failed")
    persisted_fields = (
        "original_candidate_turnover", "local_turnover", "reconstructed_turnover",
        "owner_turnover", "candidate_volume", "canonical_volume", "reconstructed_volume",
        "canonical_low", "canonical_high", "floorsheet_source_sha256",
        "source_consolidated_status", "source_ca_clearance", "source_admission_status",
        "admission_status", "certified",
    )
    query = ", ".join(("symbol", "security_id", "trade_date") + persisted_fields)
    with duckdb.connect(str(target), read_only=True) as connection:
        rows = connection.execute(
            f"SELECT {query} FROM restricted_candidates"
        ).fetchall()
    actual = {tuple(row[:3]): tuple(row[3:]) for row in rows}
    expected = {}
    for identity, correction in corrections.items():
        day = identity[2]
        expected[identity] = (
            None, None, None, correction["amount"], None, None, correction["volume"],
            None, None, sessions[day]["evidence_sha256"],
            "OWNER_APPROVED_TURNOVER_ONLY", ledger[identity]["ca_clearance"],
            "NOT_ADMITTED", "NOT_ADMITTED", False,
        )
    require(len(rows) == len(expected) and actual == expected,
            "Persisted exact-key restricted fields did not match the pinned correction, ledger and session inputs")
    return report


def install(root, ledger_path=None):
    root = root.resolve(strict=True)
    destination = root.parent / RELEASE
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"Version already exists: {destination}")
    overlay = overlay_directory(root)

    # Hash and parse the same private bytes. Caller-controlled source paths are
    # never reopened for parsing after their pinned digest has been checked.
    with TemporaryDirectory(prefix=".t04-restricted-", dir=destination.parent) as directory:
        work = Path(directory)
        snapshots = work / "verified-inputs"
        snapshots.mkdir(mode=0o700)
        manifest_snapshot = snapshots / MANIFEST
        provenance_snapshot = snapshots / PROVENANCE
        corrections_snapshot = snapshots / CORRECTIONS
        snapshot_input(overlay / MANIFEST, manifest_snapshot, MANIFEST_SHA)
        provenance_bytes = snapshot_input(overlay / PROVENANCE, provenance_snapshot, PROVENANCE_SHA)
        corrections_bytes = snapshot_input(overlay / CORRECTIONS, corrections_snapshot, CORRECTIONS_SHA)
        provenance = json.loads(provenance_bytes)
        corrections = index(corrections_bytes, CORRECTIONS)
        protected = {tuple(identity) for identity in provenance["protected_owner_closed_keys"]}
        require(len(corrections) == CORRECTION_ROWS and not protected.intersection(corrections),
                "Correction count or protected owner decision mismatch")

        ledger_snapshot = snapshots / "ledger.csv"
        if ledger_path is None:
            with urlopen(LEDGER_URL, timeout=90) as response:
                ledger_bytes = verified_snapshot(response, ledger_snapshot, LEDGER_SHA)
        else:
            ledger_bytes = snapshot_input(ledger_path, ledger_snapshot, LEDGER_SHA)
        ledger = index(ledger_bytes, "ledger.csv")
        require(len(ledger) == LEDGER_ROWS and all(row["eligible"] == "BLOCKED" for row in ledger.values()),
                "Canonical baseline row count or disposition mismatch")
        require(corrections.keys() <= ledger.keys(), "Correction without an exact canonical identity")

        source = work / "source.duckdb"
        target = work / "restricted_candidates.duckdb"
        build_source(source, corrections, ledger, provenance["sessions"])
        arguments = {
            "expected_source_database_sha256": importer.sha256_file(source),
            "expected_source_sha256": CORRECTIONS_SHA,
            "expected_rows": CORRECTION_ROWS,
        }
        verify_rollback(source, work / "rollback-drill.duckdb", arguments)
        first = importer.import_restricted_candidates(source, target, **arguments)
        replay = importer.import_restricted_candidates(source, target, **arguments)
        require(first["rows_inserted"] == CORRECTION_ROWS and replay["rows_inserted"] == 0
                and replay["rows_duplicate"] == CORRECTION_ROWS, "Import or idempotent replay count mismatch")
        report = verify_readback(target, corrections, ledger, provenance["sessions"], arguments)
        for path, digest in (
            (ledger_snapshot, LEDGER_SHA),
            (corrections_snapshot, CORRECTIONS_SHA),
            (manifest_snapshot, MANIFEST_SHA),
            (provenance_snapshot, PROVENANCE_SHA),
        ):
            require_digest(path, digest)

        receipt = work / "installation-receipt.json"
        result = {
            "mode": "RESTRICTED_STAGING_ONLY",
            "database": str(destination / target.name),
            "database_sha256": importer.sha256_file(target),
            "ledger_sha256": LEDGER_SHA,
            "manifest_sha256": MANIFEST_SHA,
            "input_snapshots_verified": True,
            "ledger_identities": LEDGER_ROWS,
            "corrections_sha256": CORRECTIONS_SHA,
            "provenance_sha256": PROVENANCE_SHA,
            "read_back": report["rows_on_disk"],
            "preserved_dispositions": provenance["final_dispositions"],
            "replay_duplicates": replay["rows_duplicate"],
            "transaction_rollback_verified": True,
            "certified": report["certified"],
            "admitted": report["admitted"],
            "production": report["production"],
            "ai_buy": report["ai_buy"],
        }
        receipt.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

        # Stage both deliverables before publication. The final destination is
        # created by one same-filesystem directory rename, never piecemeal.
        staged_release = work / "complete-release"
        staged_release.mkdir(mode=0o700)
        target.rename(staged_release / target.name)
        receipt.rename(staged_release / receipt.name)
        with publication_lock(destination):
            if destination.exists() or destination.is_symlink():
                raise FileExistsError(f"Version already exists: {destination}")
            # Flush both deliverables and their directory before the atomic rename.
            # Flush the destination parent afterwards to persist the new name.
            # If that final flush fails, preserve the published pair for inspection;
            # never delete or overwrite a possibly complete release.
            sync_path(staged_release / target.name)
            sync_path(staged_release / receipt.name)
            sync_path(staged_release)
            sync_path(destination.parent)
            publish_directory(staged_release, destination)
            sync_path(destination.parent)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("overlay", type=Path, help="Extracted PR #119 artifact directory")
    parser.add_argument("--ledger", type=Path, help="Existing copy of the exact pinned certification ledger")
    args = parser.parse_args()
    try:
        print(json.dumps(install(args.overlay, args.ledger), indent=2))
    except (OSError, ValueError, KeyError, duckdb.Error) as exc:
        parser.exit(1, f"T04 installation stopped: {exc}\n")


if __name__ == "__main__":
    main()

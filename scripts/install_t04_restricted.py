#!/usr/bin/env python3
"""Create a versioned T04 restricted DuckDB overlay with verified rollback."""
from __future__ import annotations

import argparse
import csv
import json
import sys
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


def require(condition, message):
    if not condition:
        raise ValueError(message)


def require_digest(path, digest):
    require(importer.sha256_file(path) == digest, f"SHA-256 mismatch: {path}")


def overlay_directory(root):
    matches = [
        file.parent for file in root.rglob(CORRECTIONS)
        if all((file.parent / name).is_file() for name in (PROVENANCE, MANIFEST))
    ]
    require(len(matches) == 1, "Expected one extracted PR #119 overlay containing all three input files")
    return matches[0]


def index(path):
    rows = {}
    with path.open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            identity = tuple(row[field] for field in KEY)
            require(all(identity) and identity not in rows, f"Blank or duplicate identity in {path}")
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


def verify_readback(target, corrections, arguments):
    report = importer.integrity_report(target, **arguments)
    require(report["ok"] and importer.admitted_candidates(target) == [],
            "Persisted restricted integrity or admission check failed")
    with duckdb.connect(str(target), read_only=True) as connection:
        rows = connection.execute(
            "SELECT symbol, security_id, trade_date, owner_turnover FROM restricted_candidates"
        ).fetchall()
    expected = {identity: row["amount"] for identity, row in corrections.items()}
    require(len(rows) == len(expected) and {tuple(row[:3]): row[3] for row in rows} == expected,
            "Persisted exact-key turnover read-back did not match the pinned overlay")
    return report


def install(root, ledger_path=None):
    root = root.resolve(strict=True)
    destination = root.parent / RELEASE
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"Version already exists: {destination}")
    overlay = overlay_directory(root)
    require_digest(overlay / MANIFEST, MANIFEST_SHA)
    require_digest(overlay / PROVENANCE, PROVENANCE_SHA)
    require_digest(overlay / CORRECTIONS, CORRECTIONS_SHA)
    provenance = json.loads((overlay / PROVENANCE).read_bytes())
    corrections = index(overlay / CORRECTIONS)
    protected = {tuple(identity) for identity in provenance["protected_owner_closed_keys"]}
    require(len(corrections) == CORRECTION_ROWS and not protected.intersection(corrections),
            "Correction count or protected owner decision mismatch")

    with TemporaryDirectory(prefix=".t04-restricted-", dir=destination.parent) as directory:
        work = Path(directory)
        if ledger_path is None:
            ledger_path = work / "ledger.csv"
            with urlopen(LEDGER_URL, timeout=90) as response:
                ledger_path.write_bytes(response.read(48 * 1024 * 1024))
        require_digest(ledger_path, LEDGER_SHA)
        ledger = index(ledger_path)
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
        report = verify_readback(target, corrections, arguments)
        for path, digest in ((ledger_path, LEDGER_SHA), (overlay / CORRECTIONS, CORRECTIONS_SHA),
                             (overlay / MANIFEST, MANIFEST_SHA), (overlay / PROVENANCE, PROVENANCE_SHA)):
            require_digest(path, digest)

        receipt = work / "installation-receipt.json"
        result = {
            "mode": "RESTRICTED_STAGING_ONLY",
            "database": str(destination / target.name),
            "database_sha256": importer.sha256_file(target),
            "ledger_sha256": LEDGER_SHA,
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
        destination.mkdir(mode=0o700)
        target.rename(destination / target.name)
        receipt.rename(destination / receipt.name)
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

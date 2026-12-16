#!/usr/bin/env python3
"""Validate and stage owner-selected turnover; never claim raw floorsheet lineage."""
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
import argparse
import json
import tempfile
import os
from unittest.mock import patch

from install_t04_restricted import (
    snapshot_input, index, require, KEY, LEDGER_SHA, LEDGER_ROWS,
    CORRECTIONS_SHA, PROVENANCE_SHA, build_source, importer, duckdb,
)

POLICY_SHA = "0fd29cd91b46f0097b79ede27e31c0c5b57998f224e1870f7ca20ab34ed71612"
OVERLAY_SHA = "df3e1ae55621570926683d0f9e1ce72a234b37210254403a1451bb79293affbb"
SELECTED = "OWNER_SELECTED_CHUKUL_NO_FURTHER_VERIFICATION"
CORRECTED = "OWNER_APPROVED_FINAL_TURNOVER"
UNRESOLVED = "UNRESOLVED_EXISTING_VALUE_RETAINED"
PRIOR = "COMPLETED_PREVIOUSLY_SKIPPED_"
COUNTS = {SELECTED: 1044, CORRECTED: 590, UNRESOLVED: 3319,
          PRIOR + "MAINTAIN_PRIOR_DISPOSITION": 13, PRIOR + "OWNER_DECISION": 1}


def amount(raw):
    try:
        value = Decimal(raw)
    except (InvalidOperation, TypeError):
        raise ValueError("Invalid turnover") from None
    require(value.is_finite() and value > 0, "Invalid turnover")
    return value


def validate(policy, overlay, corrections, ledger):
    require(Counter(r["final_disposition"] for r in policy.values()) == COUNTS,
            "Policy disposition counts differ")
    require(len(ledger) == LEDGER_ROWS and all(r["eligible"] == "BLOCKED" for r in ledger.values()),
            "Ledger denominator or gate differs")
    require(policy.keys() <= ledger.keys(), "Orphan policy identity")
    require(overlay.keys() == {k for k, r in policy.items() if r["final_disposition"] == SELECTED},
            "Chukul cohort differs")
    require(corrections.keys() == {k for k, r in policy.items() if r["final_disposition"] == CORRECTED},
            "Correction cohort differs")
    require(policy.get(("CYCL", "8065", "2022-06-22"), {}).get("final_disposition") == PRIOR + "OWNER_DECISION",
            "Protected CYCL decision differs")
    require(all(r["independently_certified"] == r["admitted"] == "false" for r in policy.values()),
            "Policy contains promoted row")
    for key, row in corrections.items():
        require(policy[key]["owner_approval_status"] == "APPROVED_BY_OWNER_DIRECTIVE_2026_12_14", "Correction approval differs")
        require(amount(row["amount"]) == amount(policy[key]["effective_turnover_npr"]), "Correction amount differs")
    rows = []
    for key, row in sorted(overlay.items()):
        p = policy[key]
        require(row["provider"] == "Chukul" and row["owner_disposition"] == SELECTED
                and p["owner_approval_status"] == "OWNER_SELECTED_CHUKUL", "Invalid owner selection")
        require(row["independently_certified"] == row["admitted"] == "false", "Promoted selection")
        require(amount(row["amount"]) == amount(p["effective_turnover_npr"]), "Selection amount differs")
        # The overlay digest belongs to batch lineage, not to a raw floorsheet.
        rows.append((*key, None, None, None, row["amount"], None, None, None,
                     None, None, None, SELECTED, ledger[key]["ca_clearance"], "NOT_ADMITTED"))
    return rows


def qualify(evidence, ledger_path, *, staged_database=None):
    # Temporary sandbox only; no existing release or canonical database is written.
    with tempfile.TemporaryDirectory(prefix="t04-chukul-qualification-") as directory:
        work = Path(directory)
        def read(path, digest):
            return index(snapshot_input(path, work / path.name, digest), path.name)
        policy = read(evidence / "owner_policy_register_4967.csv", POLICY_SHA)
        overlay = read(evidence / "owner_selected_chukul_overlay_1044.csv", OVERLAY_SHA)
        corrections = read(evidence / "owner_approved_floorsheet.csv", CORRECTIONS_SHA)
        ledger = read(ledger_path, LEDGER_SHA)
        rows = validate(policy, overlay, corrections, ledger)
        provenance = json.loads(snapshot_input(evidence / 'provenance.json', work / 'provenance.json', PROVENANCE_SHA))
        protected = {tuple(k) for k in provenance['protected_owner_closed_keys']}
        require(not protected.intersection(overlay) and not protected.intersection(corrections), 'Protected identity selected')
        source, target = work / "source.duckdb", work / "restricted.duckdb"
        fields = ", ".join(f"{c} VARCHAR" for c in importer.EXPECTED_SOURCE_COLUMNS)
        with duckdb.connect(str(source)) as con:
            con.execute(f"CREATE TABLE restricted_candidates ({fields})")
            con.executemany("INSERT INTO restricted_candidates VALUES (" +
                            ", ".join("?" for _ in importer.EXPECTED_SOURCE_COLUMNS) + ")", rows)
        args = dict(expected_source_database_sha256=importer.sha256_file(source),
                    expected_source_sha256=OVERLAY_SHA, expected_rows=1044)
        class RollbackProbe(Exception):
            pass

        original = importer._insert_rows
        def interrupt(con, candidates):
            require(original(con, candidates) == 1044, "Rollback insert count differs")
            raise RollbackProbe()

        rollback_target = work / "rollback.duckdb"
        try:
            with patch.object(importer, "_insert_rows", side_effect=interrupt):
                importer.import_restricted_candidates(source, rollback_target, **args)
        except RollbackProbe:
            rollback = importer.integrity_report(rollback_target)
            require(rollback["ok"] and rollback["rows_on_disk"] == rollback["batch_count"] == 0,
                    "Rollback left persisted rows or batches")
        else:
            raise ValueError("Rollback probe did not interrupt the insert")
        first = importer.import_restricted_candidates(source, target, **args)
        replay = importer.import_restricted_candidates(source, target, **args)
        report = importer.integrity_report(target, **args)
        require(first["rows_inserted"] == replay["rows_duplicate"] == 1044
                and replay["rows_inserted"] == 0 and report["ok"], "Import/replay failed")
        persisted = ("symbol", "security_id", "trade_date", "original_candidate_turnover",
                     "local_turnover", "reconstructed_turnover", "owner_turnover",
                     "candidate_volume", "canonical_volume", "reconstructed_volume",
                     "canonical_low", "canonical_high", "floorsheet_source_sha256",
                     "source_consolidated_status", "source_ca_clearance", "source_admission_status",
                     "admission_status", "certified")
        with duckdb.connect(str(target), read_only=True) as con:
            actual = con.execute("SELECT " + ", ".join(persisted) +
                                 " FROM restricted_candidates").fetchall()
        require(len(actual) == len(rows) and set(actual) == {r + ("NOT_ADMITTED", False) for r in rows},
                "Exact persisted row mismatch")
        require(importer.admitted_candidates(target) == [], "Unexpected admission")
        # Verify both cohorts coexist without changing any persisted Chukul field.
        correction_source = work / "corrections.duckdb"
        build_source(correction_source, corrections, ledger, provenance["sessions"])
        correction_args = dict(expected_source_database_sha256=importer.sha256_file(correction_source),
                               expected_source_sha256=CORRECTIONS_SHA, expected_rows=590)
        with duckdb.connect(str(correction_source), read_only=True) as con:
            original_rows = con.execute("SELECT * FROM restricted_candidates").fetchall()
        # Exercise rollback against an already populated target, not only an empty store.
        def interrupt_correction(con, candidates):
            require(original(con, candidates) == 590, "Combined rollback insert count differs")
            raise RollbackProbe()

        before = importer.integrity_report(target, **args)
        try:
            with patch.object(importer, "_insert_rows", side_effect=interrupt_correction):
                importer.import_restricted_candidates(correction_source, target, **correction_args)
        except RollbackProbe:
            after = importer.integrity_report(target, **args)
            with duckdb.connect(str(target), read_only=True) as con:
                retained = con.execute("SELECT " + ", ".join(persisted) +
                                       " FROM restricted_candidates").fetchall()
            require(before == after and after["ok"] and len(retained) == len(actual)
                    and set(retained) == set(actual), "Combined rollback changed existing records or batches")
        else:
            raise ValueError("Combined rollback probe did not interrupt the insert")
        combined_first = importer.import_restricted_candidates(correction_source, target, **correction_args)
        combined_replay = importer.import_restricted_candidates(correction_source, target, **correction_args)
        chukul_replay = importer.import_restricted_candidates(source, target, **args)
        combined_report = importer.integrity_report(target, expected_rows=1634)
        with duckdb.connect(str(target), read_only=True) as con:
            combined = con.execute("SELECT " + ", ".join(persisted) + " FROM restricted_candidates").fetchall()
        expected = {r + ("NOT_ADMITTED", False) for r in rows + original_rows}
        require(len(combined) == len(expected) == 1634 and set(combined) == expected,
                "Combined persisted values differ")
        require(len({r[:3] for r in combined}) == 1634, "Combined identity duplicate")
        require(combined_first["rows_inserted"] == combined_replay["rows_duplicate"] == 590
                and combined_replay["rows_inserted"] == chukul_replay["rows_inserted"] == 0
                and chukul_replay["rows_duplicate"] == 1044 and combined_report["ok"]
                and not importer.admitted_candidates(target), "Combined integrity or replay failed")
        if staged_database is not None:
            # Caller owns a private staging directory on the destination filesystem.
            with target.open("rb") as reader, Path(staged_database).open("xb") as writer:
                while chunk := reader.read(1024 * 1024):
                    writer.write(chunk)
                writer.flush()
                os.fsync(writer.fileno())
            require(importer.sha256_file(target) == importer.sha256_file(staged_database), "Staged database copy differs")
        return {"combined_rollback_verified": True, "combined_readback": len(combined), "combined_correction_replay": 590,
                "combined_chukul_replay": 1044, "mode": "TEMPORARY_RESTRICTED_QUALIFICATION_ONLY", "selected": len(rows),
                "preserved_corrections": len(corrections), "unresolved": 3319,
                "prior": 14, "readback": len(actual), "replay_duplicates": replay["rows_duplicate"],
                "certified": 0, "admitted": 0, "production": "HOLD", "ai_buy": "DISABLED",
                "owner_overlay_sha256": OVERLAY_SHA, "raw_chukul_bytes_verified": False, "rollback_verified": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("ledger", type=Path)
    args = parser.parse_args()
    print(json.dumps(qualify(args.evidence, args.ledger), indent=2))

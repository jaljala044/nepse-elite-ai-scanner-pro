import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from build_security_master_runtime_config import build, convert_row, main

COLUMNS = ["security_id", "symbol", "isin", "instrument_type",
           "permitted_to_trade", "active_status",
           "classification_trading_start_date", "lifecycle_valid_from",
           "lifecycle_valid_to", "lifecycle_evidence_status",
           "lifecycle_evidence_uri", "first_executed_trade_date",
           "lifecycle_event_count"]


def _row(**overrides):
    base = {c: "" for c in COLUMNS}
    base.update({
        "security_id": "131", "symbol": "NABIL", "isin": "NPE025A00004",
        "instrument_type": "equity", "permitted_to_trade": "Y",
        "active_status": "A", "classification_trading_start_date": "2007-07-25",
        "lifecycle_valid_from": "", "lifecycle_valid_to": "",
        "lifecycle_evidence_status": "unverified",
        "lifecycle_evidence_uri": "", "first_executed_trade_date": "",
        "lifecycle_event_count": "0"})
    base.update(overrides)
    return base


class ConvertRowTests(unittest.TestCase):
    def test_unverified_row_never_sets_verification_flags(self):
        record, errors = convert_row(_row(), line=2)
        self.assertEqual(errors, [])
        self.assertEqual(record["evidence_tier"], "current_snapshot_only")
        self.assertFalse(record["stable_id_verified"])
        self.assertFalse(record["effective_date_verified"])
        # Coverage boundary falls back to trading start; never upgrades.
        self.assertEqual(record["valid_from"], "2007-07-25")

    def test_primary_verified_row_sets_both_flags(self):
        record, errors = convert_row(_row(
            lifecycle_evidence_status="verified_primary_notice",
            lifecycle_valid_from="2020-01-01",
            lifecycle_evidence_uri="https://nepalstock.example/classification"),
            line=2)
        self.assertEqual(errors, [])
        self.assertEqual(record["evidence_tier"], "primary_nepse_notice")
        self.assertTrue(record["stable_id_verified"])
        self.assertTrue(record["effective_date_verified"])
        self.assertEqual(record["valid_from"], "2020-01-01")

    def test_primary_status_without_valid_from_keeps_date_unverified(self):
        record, errors = convert_row(_row(
            lifecycle_evidence_status="verified_primary_notice",
            lifecycle_evidence_uri="https://nepalstock.example/x"), line=2)
        self.assertEqual(errors, [])
        self.assertTrue(record["stable_id_verified"])
        self.assertFalse(record["effective_date_verified"])

    def test_secondary_rows_cannot_claim_verification(self):
        for status, tier in (
                ("verified_secondary_notice", "secondary_notice"),
                ("verified_secondary_first_trade_archive_match",
                 "secondary_first_trade_archive_match")):
            record, errors = convert_row(_row(
                lifecycle_evidence_status=status,
                lifecycle_valid_from="2019-05-01",
                lifecycle_evidence_uri="https://example.invalid/notice"),
                line=2)
            self.assertEqual(errors, [])
            self.assertEqual(record["evidence_tier"], tier)
            self.assertFalse(record["stable_id_verified"])
            self.assertFalse(record["effective_date_verified"])

    def test_unmapped_values_fail_closed(self):
        for overrides in (
                {"active_status": "X"},
                {"instrument_type": "warrant"},
                {"lifecycle_evidence_status": "made_up"},
                {"security_id": "abc"},
                {"classification_trading_start_date": "",
                 "lifecycle_valid_from": ""},
                {"lifecycle_valid_from": "2020-01-01",
                 "lifecycle_valid_to": "2019-01-01"},
        ):
            with self.subTest(overrides=overrides):
                record, errors = convert_row(_row(**overrides), line=2)
                self.assertIsNone(record)
                self.assertTrue(errors)


class BuildTests(unittest.TestCase):
    def _write_csv(self, path: Path, rows):
        with path.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(rows)

    def test_build_emits_valid_records_and_report(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "master.csv"
            self._write_csv(src, [
                _row(security_id="1", symbol="AAA",
                     lifecycle_evidence_status="verified_primary_notice",
                     lifecycle_valid_from="2020-01-01",
                     lifecycle_evidence_uri="https://nepalstock.example/1"),
                _row(security_id="2", symbol="BBB"),
            ])
            records, report, sha = build(src)
            self.assertEqual(len(records), 2)
            self.assertEqual(report["error_count"], 0)
            self.assertEqual(report["record_count"], 2)
            self.assertEqual(len(sha), 64)
            self.assertEqual(report["admitted_records"], 0)
            self.assertEqual(report["stable_id_verified_count"], 1)

    def test_build_fails_closed_on_any_bad_row(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "master.csv"
            self._write_csv(src, [
                _row(security_id="1", symbol="AAA"),
                _row(security_id="2", symbol="BBB", active_status="X"),
            ])
            records, report, _ = build(src)
            self.assertEqual(len(records), 1)
            self.assertEqual(report["error_count"], 1)

    def test_main_refuses_partial_export(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "master.csv"
            self._write_csv(src, [_row(active_status="X")])
            out = Path(td) / "out.json"
            self.assertEqual(main(["--input", str(src),
                                   "--output", str(out)]), 1)
            self.assertFalse(out.exists())

    def test_main_writes_json_and_report(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "master.csv"
            self._write_csv(src, [_row()])
            out = Path(td) / "out.json"
            report_path = Path(td) / "report.json"
            self.assertEqual(main(["--input", str(src), "--output", str(out),
                                   "--report", str(report_path)]), 0)
            payload = json.loads(out.read_text())
            self.assertEqual(len(payload), 1)
            self.assertEqual(payload[0]["symbol"], "NABIL")
            self.assertTrue(report_path.is_file())


if __name__ == "__main__":
    unittest.main()

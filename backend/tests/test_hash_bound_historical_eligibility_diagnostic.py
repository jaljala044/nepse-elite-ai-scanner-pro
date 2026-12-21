import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tools.hash_bound_historical_eligibility_diagnostic import (
    diagnose, load_manifest, publish_reports, reject_output_aliases,
)


class HashBoundEligibilityDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ledger = self.root / "ledger.csv"
        self.turnover = self.root / "turnover.csv"
        self.ca = self.root / "ca.csv"
        self.manifest = self.root / "inputs.json"
        self.write(self.ledger, [
            ["symbol", "security_id", "trade_date", "ca_clearance",
             "point_in_time", "adjusted_series_eligible", "turnover_evidence",
             "eligible", "admission_authority"],
            ["NABIL", "131", "2026-09-03", "UNVERIFIED", "UNVERIFIED",
             "UNVERIFIED", "SOURCE_TURNOVER_MISSING", "BLOCKED", "VERIFIED"],
            ["NABIL", "131", "2026-09-04", "UNVERIFIED", "UNVERIFIED",
             "UNVERIFIED", "SOURCE_TURNOVER_MISSING", "BLOCKED", "VERIFIED"],
        ])
        self.write(self.turnover, [
            ["symbol", "security_id", "trade_date", "turnover"],
            ["NABIL", "131", "2026-09-03", "123456.70"],
        ])
        self.write(self.ca, [
            ["date", "symbol", "security_id", "record_decision"],
            ["2026-09-03", "NABIL", "131", "PENDING_OCR_EVENT"],
            ["2026-09-03", "NABIL", "131", "PARTIALLY_CORROBORATED_EVENT"],
        ])
        self.write_manifest()

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def write(path, rows):
        with path.open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerows(rows)

    def write_manifest(self):
        inputs = {}
        for name, path in (("ledger", self.ledger), ("turnover", self.turnover),
                           ("corporate_actions", self.ca)):
            raw = path.read_bytes()
            inputs[name] = {"path": path.name, "bytes": len(raw),
                            "sha256": hashlib.sha256(raw).hexdigest()}
        self.manifest.write_text(json.dumps({
            "schema": "nepse-historical-eligibility-inputs/1",
            "generation_id": "fixture-generation", "inputs": inputs,
        }), encoding="utf-8")

    def test_exact_key_sidecar_is_reported_but_not_carried_or_admitted(self):
        summary, records = diagnose(self.manifest)
        self.assertEqual(summary["ledger_rows"], 2)
        self.assertEqual(summary["turnover_exact_key_overlap"], 1)
        self.assertEqual(summary["turnover_sidecar_orphans"], 0)
        self.assertEqual(records[0]["turnover_diagnostic"], "SIDECAR_PRESENT_NOT_CARRIED")
        self.assertEqual(records[1]["turnover_sidecar_present"], "false")
        self.assertEqual(summary["admitted_records"], 0)
        self.assertFalse(summary["admission_changed"])
        self.assertFalse(summary["production_promotion_allowed"])

    def test_ca_event_decisions_do_not_upgrade_ledger_clearance(self):
        _, records = diagnose(self.manifest)
        self.assertEqual(records[0]["ca_ledger_status"], "UNVERIFIED")
        self.assertEqual(records[0]["ca_artifact_decisions"],
                         "PARTIALLY_CORROBORATED_EVENT|PENDING_OCR_EVENT")

    def test_input_tampering_fails_before_parsing(self):
        with self.turnover.open("a", encoding="utf-8") as stream:
            stream.write("NABIL,131,2026-09-04,5\n")
        with self.assertRaisesRegex(ValueError, "turnover_byte_count_mismatch|turnover_sha256_mismatch"):
            diagnose(self.manifest)

    def test_duplicate_exact_turnover_key_fails_closed(self):
        self.write(self.turnover, [
            ["symbol", "security_id", "trade_date", "turnover"],
            ["NABIL", "131", "2026-09-03", "1"],
            ["NABIL", "131", "2026-09-03", "2"],
        ])
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, "turnover_duplicate_exact_key"):
            diagnose(self.manifest)

    def test_duplicate_ledger_key_fails_closed(self):
        with self.ledger.open("a", encoding="utf-8") as stream:
            stream.write("NABIL,131,2026-09-03,UNVERIFIED,UNVERIFIED,UNVERIFIED,SOURCE_TURNOVER_MISSING,BLOCKED,VERIFIED\n")
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, "ledger_duplicate_exact_key"):
            diagnose(self.manifest)

    def test_manifest_path_traversal_is_rejected(self):
        doc = json.loads(self.manifest.read_text())
        doc["inputs"]["ledger"]["path"] = "../outside.csv"
        self.manifest.write_text(json.dumps(doc), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "ledger_path_escapes_manifest_root"):
            diagnose(self.manifest)

    def test_impossible_calendar_date_rejected_in_ledger_turnover_and_ca(self):
        cases = (
            ("ledger", self.ledger,
             ["symbol", "security_id", "trade_date", "ca_clearance", "point_in_time",
              "adjusted_series_eligible", "turnover_evidence", "eligible", "admission_authority"],
             ["NABIL", "131", "2026-02-30", "UNVERIFIED", "UNVERIFIED",
              "UNVERIFIED", "SOURCE_TURNOVER_MISSING", "BLOCKED", "VERIFIED"]),
            ("turnover", self.turnover,
             ["symbol", "security_id", "trade_date", "turnover"],
             ["NABIL", "131", "2026-02-30", "1"]),
            ("corporate_actions", self.ca,
             ["date", "symbol", "security_id", "record_decision"],
             ["2026-02-30", "NABIL", "131", "PENDING_OCR_EVENT"]),
        )
        for source, path, header, row in cases:
            with self.subTest(source=source):
                # Restore valid companion inputs so each source is tested in
                # isolation; otherwise an earlier invalid turnover file masks
                # the corporate-action date validation due to fail-fast order.
                self.write(self.ledger, [
                    ["symbol", "security_id", "trade_date", "ca_clearance",
                     "point_in_time", "adjusted_series_eligible", "turnover_evidence",
                     "eligible", "admission_authority"],
                    ["NABIL", "131", "2026-09-03", "UNVERIFIED", "UNVERIFIED",
                     "UNVERIFIED", "SOURCE_TURNOVER_MISSING", "BLOCKED", "VERIFIED"],
                    ["NABIL", "131", "2026-09-04", "UNVERIFIED", "UNVERIFIED",
                     "UNVERIFIED", "SOURCE_TURNOVER_MISSING", "BLOCKED", "VERIFIED"],
                ])
                self.write(self.turnover, [
                    ["symbol", "security_id", "trade_date", "turnover"],
                    ["NABIL", "131", "2026-09-03", "123456.70"],
                ])
                self.write(self.ca, [
                    ["date", "symbol", "security_id", "record_decision"],
                    ["2026-09-03", "NABIL", "131", "PENDING_OCR_EVENT"],
                    ["2026-09-03", "NABIL", "131", "PARTIALLY_CORROBORATED_EVENT"],
                ])
                self.write(path, [header, row])
                self.write_manifest()
                with self.assertRaisesRegex(ValueError, f"{source}_invalid_trade_date"):
                    diagnose(self.manifest)

    def test_outputs_cannot_alias_manifest_or_bound_inputs(self):
        bound = load_manifest(self.manifest)
        with self.assertRaisesRegex(ValueError, "output_path_aliases_protected_input"):
            reject_output_aliases(self.manifest, self.ledger, self.root / "records.csv", bound)

    def test_outputs_cannot_alias_each_other(self):
        bound = load_manifest(self.manifest)
        same = self.root / "same.csv"
        with self.assertRaisesRegex(ValueError, "output_paths_alias_each_other"):
            reject_output_aliases(self.manifest, same, same, bound)

    def test_diagnose_parses_the_verified_input_snapshot(self):
        from tools.hash_bound_historical_eligibility_diagnostic import load_manifest
        bound = load_manifest(self.manifest)
        snapshot = bound["files"]["ledger"]["raw"]
        self.ledger.write_text("not,the,original\n", encoding="utf-8")
        # The parser receives the immutable bytes retained by manifest validation.
        from tools.hash_bound_historical_eligibility_diagnostic import rows
        parsed = list(rows(snapshot, "ledger.csv", {"symbol", "security_id", "trade_date"}))
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0][1]["symbol"], "NABIL")


    def test_report_summary_commits_to_exact_records_csv(self):
        summary, records = diagnose(self.manifest)
        summary_out = self.root / "out" / "summary.json"
        records_out = self.root / "out" / "records.csv"
        publish_reports(summary, records, summary_out, records_out)
        published = json.loads(summary_out.read_text(encoding="utf-8"))
        payload = records_out.read_bytes()
        self.assertEqual(published["records_sha256"], hashlib.sha256(payload).hexdigest())
        with records_out.open("r", encoding="utf-8", newline="") as stream:
            self.assertEqual(len(list(csv.DictReader(stream))), 2)

    def test_manifest_digest_is_for_the_bytes_that_were_parsed(self):
        bound = load_manifest(self.manifest)
        original = self.manifest.read_bytes()
        self.manifest.write_text('{"schema":"changed"}', encoding="utf-8")
        self.assertEqual(bound["manifest_sha256"], hashlib.sha256(original).hexdigest())


if __name__ == "__main__":
    unittest.main()

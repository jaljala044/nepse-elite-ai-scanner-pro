import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tools.hash_bound_historical_eligibility_diagnostic import diagnose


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


if __name__ == "__main__":
    unittest.main()

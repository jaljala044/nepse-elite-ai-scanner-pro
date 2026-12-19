import csv
import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "publish_issue5_review_ledger.py"
SPEC = importlib.util.spec_from_file_location("publish_issue5_review_ledger", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

class PublishIssue5ReviewLedgerTests(unittest.TestCase):
    def _input(self, root):
        source = root / "input.csv"
        fields = ["repository","commit_sha","path","file_sha256","symbol",
                  "previous_date","current_date","previous_csv_line","current_csv_line",
                  "calendar_day_gap","ohlc_bounds_valid","previous_calendar_status",
                  "current_calendar_status","project_session_gap","session_join_classification"]
        rows = [
            ["repo/a","a"*40,"x.csv","b"*64,"AAA","2024-01-01","2024-01-02","2","3","1","True","project_accepted_open","project_accepted_open","1","adjacent_project_sessions_review"],
            ["repo/a","a"*40,"x.csv","b"*64,"AAA","2024-01-03","2024-01-06","4","5","3","True","project_accepted_open","project_accepted_open","3","intervening_project_sessions_missing_from_source_review"],
            ["repo/b","c"*40,"y.csv","d"*64,"BBB","2014-12-29","2014-12-30","2","3","1","False","project_accepted_open","verified_closed","","explicit_closure_date_conflict_review"],
        ]
        with source.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f); writer.writerow(fields); writer.writerows(rows)
        report = root / "validator.json"
        report.write_text(json.dumps({
            "input_sha256": MODULE.sha256(source), "candidate_rows": 3,
            "unique_source_occurrences": 3, "structural_findings": 1,
            "finding_counts": {"INVALID_OHLC_BOUNDS": 1},
        }), encoding="utf-8")
        return source, report

    def test_deterministic_output_and_validator_reconciliation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, report = self._input(root)
            out1, out2 = root / "one.csv", root / "two.csv"
            manifest1 = MODULE.build(source, out1, report)
            manifest2 = MODULE.build(source, out2, report)
            self.assertEqual(out1.read_bytes(), out2.read_bytes())
            self.assertEqual(manifest1["output_sha256"], manifest2["output_sha256"])
            self.assertEqual(manifest1["counts"]["candidate_rows"], 3)
            self.assertEqual(manifest1["counts"]["invalid_ohlc_geometry"], 1)
            self.assertEqual(manifest1["counts"]["multi_day_or_unparseable_date_gap"], 1)
            self.assertEqual(manifest1["counts"]["in_scope_2015_plus_rows"], 2)
            self.assertEqual(manifest1["counts"]["pre_2015_legacy_review_only_rows"], 1)
            self.assertEqual(manifest1["counts"]["session_join_classification_counts"]["adjacent_project_sessions_review"], 1)
            self.assertEqual(manifest1["counts"]["session_join_classification_counts"]["intervening_project_sessions_missing_from_source_review"], 1)
            self.assertEqual(manifest1["counts"]["source_occurrence_disposition_counts"]["INVALID_OHLC_QUARANTINED"], 1)
            self.assertEqual(manifest1["counts"]["source_occurrence_disposition_counts"]["MISSING_PROJECT_SESSIONS_REVIEW"], 1)
            self.assertFalse(manifest1["counts"]["canonical_promotion_allowed"])

    def test_schedule_evidence_is_attached_without_claiming_exchange_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, report = self._input(root)
            schedule = root / "schedule.csv"
            # Use a dedicated missing-calendar candidate; retain the shared
            # fixture for the deterministic and reconciliation tests.
            fields = next(csv.reader(source.open(encoding="utf-8", newline="")))
            with source.open(encoding="utf-8", newline="") as stream:
                candidate_rows = list(csv.DictReader(stream))
            candidate = candidate_rows[1]
            candidate["current_calendar_status"] = "not_listed"
            candidate["session_join_classification"] = "date_not_in_project_calendar_review"
            candidate["project_session_gap"] = ""
            schedule_source = root / "schedule-candidate.csv"
            with schedule_source.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\\n")
                writer.writeheader()
                writer.writerow(candidate)
            schedule_report = root / "schedule-validator.json"
            schedule_report.write_text(json.dumps({
                "input_sha256": MODULE.sha256(schedule_source), "candidate_rows": 1,
                "unique_source_occurrences": 1, "structural_findings": 0,
                "finding_counts": {},
            }), encoding="utf-8")
            schedule.write_text(
                "date,valid_iso_date,affected_pairs,distinct_symbols,repositories,disposition,canonical_promotion_allowed,weekday,schedule_classification,schedule_note,independently_verified\\n"
                "2024-01-06,true,1,1,[],evidence_required,false,Saturday,scheduled_non_session_evidence_required,weekly_closure,false\\n",
                encoding="utf-8",
            )
            output = root / "review.csv"
            manifest = MODULE.build(schedule_source, output, schedule_report, schedule)
            with output.open(encoding="utf-8", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(rows[0]["schedule_pair_disposition"], "EXPECTED_NON_SESSION_DATE_NOT_EXCHANGE_VERIFIED")
            self.assertIn("candidate_date_absent_from_project_calendar", rows[0]["review_reasons"])
            self.assertIn("not_verified_exchange_closure", rows[0]["review_reasons"])
            self.assertEqual(manifest["counts"]["schedule_pair_disposition_counts"]["EXPECTED_NON_SESSION_DATE_NOT_EXCHANGE_VERIFIED"], 1)
            self.assertFalse(manifest["counts"]["canonical_promotion_allowed"])

    def test_unexpected_validator_findings_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, report = self._input(root)
            data = json.loads(report.read_text())
            data["structural_findings"] = 2
            data["finding_counts"]["NON_ADJACENT_SOURCE_LINES"] = 1
            report.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "unexpected structural findings"):
                MODULE.build(source, root / "out.csv", report)

    def test_validator_input_hash_mismatch_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, report = self._input(root)
            data = json.loads(report.read_text())
            data["input_sha256"] = "0" * 64
            report.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                MODULE.build(source, root / "out.csv", report)

    def test_duplicate_source_occurrence_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); source = root / "input.csv"
            fields = ["repository","commit_sha","path","file_sha256","symbol",
                      "previous_date","current_date","previous_csv_line","current_csv_line",
                      "calendar_day_gap","ohlc_bounds_valid"]
            row = ["repo/a","a"*40,"x.csv","b"*64,"AAA","2024-01-01","2024-01-02","2","3","1","True"]
            with source.open("w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f); writer.writerow(fields); writer.writerow(row); writer.writerow(row)
            report = root / "validator.json"
            report.write_text(json.dumps({
                "input_sha256": MODULE.sha256(source), "candidate_rows": 2,
                "unique_source_occurrences": 1, "structural_findings": 0,
                "finding_counts": {},
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate candidate occurrence"):
                MODULE.build(source, root / "out.csv", report)

if __name__ == "__main__":
    unittest.main()

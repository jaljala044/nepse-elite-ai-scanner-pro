import csv
import tempfile
import unittest
from datetime import date
from pathlib import Path

from scripts.join_gap_keys_lifecycle_calendar import join, lifecycle_state


class LifecycleGapJoinTests(unittest.TestCase):
    def write_csv(self, path, fields, rows):
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)

    def test_lifecycle_states_are_conservative(self):
        day = date(2020, 1, 1)
        self.assertEqual(lifecycle_state("2019-01-01", "verified_primary_notice", day),
                         "within_verified_lifecycle")
        self.assertEqual(lifecycle_state("2021-01-01", "verified_secondary_notice", day),
                         "pre_listing")
        self.assertEqual(lifecycle_state("", "unverified", day), "unverified_lifecycle")
        self.assertEqual(lifecycle_state("2019-01-01", "unverified", day), "unverified_lifecycle")

    def test_join_preserves_unknown_calendar_and_publishes_create_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gaps, lifecycle, calendar, output = [root / name for name in
                ("gaps.csv", "lifecycle.csv", "calendar.csv", "joined.csv")]
            self.write_csv(gaps, ["symbol", "trade_date"], [
                {"symbol": "ABC", "trade_date": "2020-01-01"},
                {"symbol": "XYZ", "trade_date": "2020-01-02"},
            ])
            self.write_csv(lifecycle, ["symbol", "valid_from", "valid_from_evidence_status"], [
                {"symbol": "ABC", "valid_from": "2019-01-01",
                 "valid_from_evidence_status": "verified_primary_notice"},
            ])
            self.write_csv(calendar, ["date", "status"], [
                {"date": "2020-01-01", "status": "project_accepted_open"},
            ])
            result = join(gaps, lifecycle, calendar, output)
            self.assertEqual(result["rows"], 2)
            with output.open(newline="", encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(rows[0]["lifecycle_state"], "within_verified_lifecycle")
            self.assertEqual(rows[0]["session_status"], "project_accepted_open")
            self.assertEqual(rows[1]["lifecycle_state"], "unverified_lifecycle")
            self.assertEqual(rows[1]["session_status"], "NOT_IN_CALENDAR")
            before = output.read_bytes()
            with self.assertRaises(FileExistsError):
                join(gaps, lifecycle, calendar, output)
            self.assertEqual(output.read_bytes(), before)

    def test_duplicate_lifecycle_and_calendar_keys_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gaps, lifecycle, calendar, output = [root / name for name in
                ("gaps.csv", "lifecycle.csv", "calendar.csv", "joined.csv")]
            self.write_csv(gaps, ["symbol", "trade_date"], [
                {"symbol": "ABC", "trade_date": "2020-01-01"},
            ])
            self.write_csv(lifecycle, ["symbol", "valid_from", "valid_from_evidence_status"], [
                {"symbol": "ABC", "valid_from": "2019-01-01",
                 "valid_from_evidence_status": "verified_primary_notice"},
                {"symbol": "ABC", "valid_from": "2019-01-02",
                 "valid_from_evidence_status": "verified_primary_notice"},
            ])
            self.write_csv(calendar, ["date", "status"], [
                {"date": "2020-01-01", "status": "project_accepted_open"},
            ])
            with self.assertRaisesRegex(ValueError, "duplicate key"):
                join(gaps, lifecycle, calendar, output)
            self.assertFalse(output.exists())

    def test_duplicate_gap_keys_fail_without_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gaps, lifecycle, calendar, output = [root / name for name in
                ("gaps.csv", "lifecycle.csv", "calendar.csv", "joined.csv")]
            self.write_csv(gaps, ["symbol", "trade_date"], [
                {"symbol": "ABC", "trade_date": "2020-01-01"},
                {"symbol": "ABC", "trade_date": "2020-01-01"},
            ])
            self.write_csv(lifecycle, ["symbol", "valid_from", "valid_from_evidence_status"], [])
            self.write_csv(calendar, ["date", "status"], [])
            with self.assertRaisesRegex(ValueError, "duplicate gap key"):
                join(gaps, lifecycle, calendar, output)
            self.assertFalse(output.exists())

    def test_malformed_calendar_date_fails_even_when_not_joined(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gaps, lifecycle, calendar, output = [root / name for name in
                ("gaps.csv", "lifecycle.csv", "calendar.csv", "joined.csv")]
            self.write_csv(gaps, ["symbol", "trade_date"], [
                {"symbol": "ABC", "trade_date": "2020-01-01"},
            ])
            self.write_csv(lifecycle, ["symbol", "valid_from", "valid_from_evidence_status"], [])
            self.write_csv(calendar, ["date", "status"], [
                {"date": "20200102", "status": "project_accepted_open"},
            ])
            with self.assertRaisesRegex(ValueError, "canonical YYYY-MM-DD"):
                join(gaps, lifecycle, calendar, output)
            self.assertFalse(output.exists())

    def test_existing_derived_column_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gaps, lifecycle, calendar, output = [root / name for name in
                ("gaps.csv", "lifecycle.csv", "calendar.csv", "joined.csv")]
            self.write_csv(gaps, ["symbol", "trade_date", "session_status"], [
                {"symbol": "ABC", "trade_date": "2020-01-01", "session_status": "source_value"},
            ])
            self.write_csv(lifecycle, ["symbol", "valid_from", "valid_from_evidence_status"], [])
            self.write_csv(calendar, ["date", "status"], [])
            with self.assertRaisesRegex(ValueError, "derived output columns"):
                join(gaps, lifecycle, calendar, output)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()

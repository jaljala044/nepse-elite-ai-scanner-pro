import csv
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from build_recent_history_target import (
    build_target, load_calendar, load_source_dates, write_report_exclusive,
)


class RecentHistoryTargetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.calendar = self.root / "calendar.csv"
        self.manifest = self.root / "source.jsonl"
        self.calendar_fields = [
            "date", "status", "source_id", "evidence_uri", "raw_evidence_sha256",
            "retrieved_at_utc", "verified_at_utc", "published_at",
        ]
        with self.calendar.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=self.calendar_fields)
            writer.writeheader()
            for day, status in [
                ("2026-11-20", "verified_open"),
                ("2026-11-23", "verified_open"),
                ("2026-11-24", "verified_open"),
                ("2026-11-25", "verified_closed"),
            ]:
                writer.writerow(self.calendar_row(day, status))
        rows = [
            {"date": "2026-11-20", "repo_id": "source/A", "path": "floorsheet/2026-11-20.csv"},
            {"date": "2026-11-23", "repo_id": "source/A", "path": "floorsheet/2026-11-23.csv"},
            {"date": "2026-11-23", "repo_id": "source/B", "path": "daily/2026-11-23.csv"},
            {"date": "2026-11-24", "repo_id": "source/B", "path": "daily/2026-11-24.csv"},
            {"date": "2026-11-25", "repo_id": "source/A", "path": "floorsheet/2026-11-25.csv"},
        ]
        self.manifest.write_text("".join(json.dumps(x) + "\n" for x in rows), encoding="utf-8")

    def calendar_row(self, day, status="verified_open", **overrides):
        row = {
            "date": day, "status": status, "source_id": "NEPSE_NOTICE",
            "evidence_uri": "https://example.invalid/notice",
            "raw_evidence_sha256": "a" * 64,
            "retrieved_at_utc": "2026-11-26T12:00:00Z",
            "verified_at_utc": "2026-11-27T12:00:00Z",
            "published_at": "2026-11-26T10:00:00Z",
        }
        row.update(overrides)
        return row

    def write_calendar(self, rows):
        with self.calendar.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=self.calendar_fields)
            writer.writeheader()
            writer.writerows(rows)

    def tearDown(self):
        self.tmp.cleanup()

    def test_only_verified_open_sessions_count(self):
        report = build_target([self.manifest], self.calendar, 2, 3)
        self.assertEqual(report["verified_open_sessions_available"], 3)
        self.assertEqual(report["verified_sessions_selected"], 3)
        self.assertTrue(report["minimum_target_met"])
        self.assertTrue(report["preferred_target_met"])
        self.assertEqual(report["selected_start_date"], "2026-11-20")
        self.assertEqual(report["selected_end_date"], "2026-11-24")
        self.assertEqual(report["selected_sessions"][-1]["sources_present"], ["source/B"])

    def test_insufficient_verified_history_does_not_promote_file_dates(self):
        report = build_target([self.manifest], self.calendar, 90, 120)
        self.assertFalse(report["minimum_target_met"])
        self.assertFalse(report["preferred_target_met"])
        self.assertEqual(report["verified_sessions_selected"], 3)
        self.assertEqual(report["source_manifest_date_count"], 4)

    def test_invalid_target_rejected(self):
        with self.assertRaises(ValueError):
            build_target([self.manifest], self.calendar, 120, 90)

    def test_boolean_target_is_not_accepted_as_integer(self):
        with self.assertRaisesRegex(ValueError, "integer"):
            build_target([self.manifest], self.calendar, True, 3)

    def test_calendar_date_must_be_canonical(self):
        self.write_calendar([self.calendar_row("20261120")])
        with self.assertRaisesRegex(ValueError, "canonical YYYY-MM-DD"):
            load_calendar(self.calendar)

    def test_verified_calendar_requires_raw_evidence_hash(self):
        self.write_calendar([self.calendar_row("2026-11-20", raw_evidence_sha256="")])
        with self.assertRaisesRegex(ValueError, "64-character hex digest"):
            load_calendar(self.calendar)

    def test_verified_calendar_rejects_malformed_raw_hash(self):
        self.write_calendar([self.calendar_row("2026-11-20", raw_evidence_sha256="xyz")])
        with self.assertRaisesRegex(ValueError, "64-character hex digest"):
            load_calendar(self.calendar)

    def test_verified_calendar_requires_timezone_aware_retrieval(self):
        self.write_calendar([self.calendar_row("2026-11-20", retrieved_at_utc="2026-11-26T12:00:00")])
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            load_calendar(self.calendar)

    def test_verified_calendar_retrieval_timestamp_must_be_utc(self):
        self.write_calendar([self.calendar_row("2026-11-20", retrieved_at_utc="2026-11-26T12:00:00+05:45")])
        with self.assertRaisesRegex(ValueError, "must use UTC"):
            load_calendar(self.calendar)

    def test_verified_timestamp_cannot_precede_retrieval(self):
        self.write_calendar([self.calendar_row(
            "2026-11-20", verified_at_utc="2026-11-25T12:00:00Z")])
        with self.assertRaisesRegex(ValueError, "cannot precede"):
            load_calendar(self.calendar)

    def test_published_timestamp_cannot_follow_retrieval(self):
        self.write_calendar([self.calendar_row(
            "2026-11-20", published_at="2026-11-27T12:01:00Z")])
        with self.assertRaisesRegex(ValueError, "cannot follow"):
            load_calendar(self.calendar)

    def test_source_manifest_date_must_be_canonical(self):
        self.manifest.write_text(json.dumps({
            "date": "20261120", "repo_id": "source/A", "path": "floorsheet/a.csv"}) + "\n")
        with self.assertRaisesRegex(ValueError, "canonical YYYY-MM-DD"):
            load_source_dates([self.manifest])

    def test_report_writer_creates_new_file(self):
        destination = self.root / "reports" / "report.json"
        write_report_exclusive(destination, {"ok": True})
        self.assertEqual(json.loads(destination.read_text()), {"ok": True})

    def test_report_writer_refuses_existing_file_without_modifying_it(self):
        destination = self.root / "report.json"
        destination.write_text("original")
        with self.assertRaises(FileExistsError):
            write_report_exclusive(destination, {"ok": False})
        self.assertEqual(destination.read_text(), "original")

    def test_report_writer_refuses_symlink(self):
        target = self.root / "target.json"
        target.write_text("original")
        link = self.root / "report.json"
        try:
            link.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable on this platform")
        with self.assertRaises(FileExistsError):
            write_report_exclusive(link, {"ok": False})
        self.assertEqual(target.read_text(), "original")


if __name__ == "__main__":
    unittest.main()

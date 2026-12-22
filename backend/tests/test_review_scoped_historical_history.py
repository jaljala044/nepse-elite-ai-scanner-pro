import csv
import hashlib
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import review_scoped_historical_history as scoped_cli
from review_scoped_historical_history import (
    build_review_report,
    main,
    write_review_report,
)


class ScopedHistoricalReviewCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.calendar = self.root / "calendar.csv"
        self.records = self.root / "records.json"
        self.lifecycle = self.root / "lifecycle.json"
        self.output = self.root / "report.json"
        with self.calendar.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow([
                "date", "status", "source_id", "evidence_uri", "raw_evidence_sha256",
                "published_at", "retrieved_at_utc", "verified_at_utc", "scope", "notes",
            ])
            writer.writerow([
                "2026-11-30", "project_accepted_open", "SS_ARCHIVE",
                "https://example.test/calendar", "", "", "", "",
                "project_baseline", "project accepted only; not exchange certified",
            ])
        self.records.write_text(json.dumps({
            "schema_version": 1, "symbol": "TEST", "records": [],
        }), encoding="utf-8")
        self.lifecycle.write_text(json.dumps({
            "schema_version": 1, "symbol": "TEST",
            "lifecycle": {"listing_date": "2020-01-01"},
        }), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, **overrides):
        args = {
            "calendar_path": self.calendar,
            "records_path": self.records,
            "lifecycle_path": self.lifecycle,
            "symbol": "TEST",
            "available_as_of": "2026-11-30T12:00:00Z",
            "years": 3,
            "required_warmup_sessions": 0,
            "minimum_sessions": 1,
        }
        args.update(overrides)
        return build_review_report(**args)

    def test_blocked_report_hashes_exact_inputs_and_never_authorizes(self):
        report = self.build()
        self.assertEqual(report["decision"], "BLOCKED")
        self.assertIn("unresolved_calendar_dates", report["review"]["blockers"])
        self.assertEqual(
            report["inputs"]["calendar"]["sha256"],
            hashlib.sha256(self.calendar.read_bytes()).hexdigest(),
        )
        self.assertEqual(
            report["inputs"]["records"]["sha256"],
            hashlib.sha256(self.records.read_bytes()).hexdigest(),
        )
        self.assertEqual(
            report["inputs"]["lifecycle"]["sha256"],
            hashlib.sha256(self.lifecycle.read_bytes()).hexdigest(),
        )
        self.assertFalse(report["authorization"]["approved_backtest"])
        self.assertFalse(report["authorization"]["canonical_promotion_allowed"])
        self.assertFalse(report["authorization"]["training_allowed"])
        self.assertFalse(report["authorization"]["production_recommendations_enabled"])

    def test_calendar_bytes_parsed_are_the_bytes_bound_to_report(self):
        original_loader = scoped_cli.load_calendar_bytes
        observed = []

        def capture(raw):
            observed.append(raw)
            return original_loader(raw)

        with patch.object(scoped_cli, "load_calendar_bytes", side_effect=capture):
            self.build()
        self.assertEqual(len(observed), 1)
        self.assertEqual(observed[0], self.calendar.read_bytes())

    def test_nested_segment_cannot_grant_replay_and_hash_is_rebound(self):
        segment = {"schema_version": "1.0",
                   "exploratory_replay_allowed": True,
                   "review_status": "ELIGIBLE_FOR_INDEPENDENT_REVIEW"}
        fake_review = {
            "segment_review": segment,
            "blockers": [],
            "review_candidate": True,
            "exploratory_replay_allowed": False,
            "approved_backtest": False,
            "canonical_promotion_allowed": False,
            "training_allowed": False,
        }
        with patch.object(scoped_cli, "review_scoped_history",
                          return_value=fake_review):
            report = self.build()
        nested = report["review"]["segment_review"]
        self.assertFalse(nested["exploratory_replay_allowed"])
        expected = hashlib.sha256(json.dumps(
            {k: v for k, v in nested.items() if k != "manifest_sha256"},
            sort_keys=True, separators=(",", ":")
        ).encode("utf-8")).hexdigest()
        self.assertEqual(nested["manifest_sha256"], expected)
        self.assertFalse(report["authorization"]["exploratory_replay_allowed"])

    def test_records_symbol_must_match_requested_symbol(self):
        payload = json.loads(self.records.read_text(encoding="utf-8"))
        payload["symbol"] = "OTHER"
        self.records.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "records_symbol_mismatch"):
            self.build()

    def test_lifecycle_symbol_must_match_requested_symbol(self):
        payload = json.loads(self.lifecycle.read_text(encoding="utf-8"))
        payload["symbol"] = "OTHER"
        self.lifecycle.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "lifecycle_symbol_mismatch"):
            self.build()

    def test_rejects_duplicate_input_paths(self):
        with self.assertRaisesRegex(ValueError, "input_paths_must_be_distinct"):
            self.build(records_path=self.calendar)

    def test_output_is_exclusive_and_cannot_replace_input(self):
        report = self.build()
        write_review_report(report, self.output, [self.calendar, self.records, self.lifecycle])
        original = self.output.read_bytes()
        with self.assertRaises(FileExistsError):
            write_review_report(report, self.output, [self.calendar, self.records, self.lifecycle])
        self.assertEqual(self.output.read_bytes(), original)
        with self.assertRaisesRegex(ValueError, "output_must_not_overwrite_an_input"):
            write_review_report(report, self.records, [self.calendar, self.records, self.lifecycle])

    def test_cli_writes_blocked_report_and_returns_two(self):
        result = main([
            "--calendar", str(self.calendar),
            "--records", str(self.records),
            "--lifecycle", str(self.lifecycle),
            "--symbol", "TEST",
            "--as-of", "2026-11-30T12:00:00Z",
            "--required-warmup-sessions", "0",
            "--minimum-sessions", "1",
            "--output", str(self.output),
        ])
        self.assertEqual(result, 2)
        saved = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(saved["decision"], "BLOCKED")
        self.assertFalse(saved["authorization"]["training_allowed"])


if __name__ == "__main__":
    unittest.main()

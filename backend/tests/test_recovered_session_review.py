from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app import recovered_session_review as review

HEADER = "date,status,source_id,evidence_uri,raw_evidence_sha256,published_at,retrieved_at_utc,verified_at_utc,scope,notes\n"
CUTOFF = "2026-12-21T10:29:00Z"


class RecoveredSessionReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.calendar = Path(self.temp.name) / "calendar.csv"
        self.calendar.write_text(HEADER)

    def test_all_229_are_review_only(self):
        before = self.calendar.read_bytes()
        output = review.build_recovered_session_review(self.calendar, CUTOFF, 3)
        self.assertEqual(output["as_of_candidate_count"], 229)
        self.assertEqual(output["positive_security_rows"], 78565)
        self.assertEqual(output["candidate_open_requires_review"], 229)
        self.assertFalse(output["calendar_promoted"])
        self.assertFalse(output["counts_toward_eligibility"])
        self.assertEqual(before, self.calendar.read_bytes())

    def test_historical_cutoff_never_backdates(self):
        output = review.build_recovered_session_review(
            self.calendar, "2026-11-26T23:59:59+05:45", 3)
        self.assertEqual(output["as_of_candidate_count"], 0)
        self.assertEqual(output["withheld_after_cutoff_count"], 228)
        self.assertEqual(output["records"], [])
        output = review.build_recovered_session_review(
            self.calendar, "2026-12-21T10:28:59Z", 5)
        self.assertEqual(output["as_of_candidate_count"], 0)
        self.assertEqual(output["withheld_after_cutoff_count"], 229)

    def test_conflicting_closed_date_is_never_rewritten(self):
        def row(day, status, verification):
            return f"{day},{status},TEST,https://example.invalid,{ 'a' * 64},,2026-11-28T00:00:00Z,{verification},all,fixture\n"
        self.calendar.write_text(HEADER + row("2025-11-27", "verified_closed", "2026-11-29T00:00:00Z") + row("2025-11-30", "verified_open", "2026-11-29T00:00:00Z") + row("2025-12-01", "verified_closed", "2026-12-22T00:00:00Z"))
        output = review.build_recovered_session_review(self.calendar, CUTOFF, 5)
        self.assertEqual(output["closure_conflict_requires_review"], 1)
        self.assertEqual(output["already_verified_open"], 1)
        self.assertEqual(output["candidate_open_requires_review"], 227)
        self.assertEqual(output["records"][2]["baseline_status_as_of"], "baseline_evidence_after_cutoff")

    def test_mutation_and_missing_ledger_fail_closed(self):
        altered = Path(self.temp.name) / "altered.json"
        altered.write_bytes(review.LEDGER.read_bytes() + b" ")
        with patch.object(review, "LEDGER", altered):
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                review.build_recovered_session_review(self.calendar, CUTOFF, 3)
        with patch.object(review, "LEDGER", altered.with_name("missing")):
            with self.assertRaises(FileNotFoundError):
                review.build_recovered_session_review(self.calendar, CUTOFF, 3)

    def test_naive_and_invalid_window_rejected(self):
        for cutoff, years in [("2026-12-21T10:29:00", 3), (CUTOFF, 4)]:
            with self.subTest(cutoff=cutoff, years=years), self.assertRaises(ValueError):
                review.build_recovered_session_review(self.calendar, cutoff, years)

import csv
import hashlib
import json
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
REVIEW = ROOT / "data/evidence/review/calendar-market-summary-2026-11-27"


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as source:
        return list(csv.DictReader(source))


class CalendarMarketSummaryReviewTests(unittest.TestCase):
    def test_pinned_response_matches_all_candidates(self):
        manifest = json.loads((REVIEW / "manifest.json").read_bytes())
        response_file = ROOT / manifest["raw_path"]
        response = response_file.read_bytes()
        archive = json.loads((response_file.parent / "capture-report.json").read_bytes())
        for field in ("source_url", "retrieved_at_utc", "response_bytes", "response_sha256"):
            self.assertEqual(manifest[field], archive[field])
        self.assertEqual(manifest["http_status"], archive["http_status"])
        self.assertEqual(manifest["http_status"], 200)
        self.assertEqual(manifest["content_type"], archive["response_headers"]["content-type"])
        self.assertEqual(manifest["repeated_browser_capture_status"],
                         "contributor_reported_not_archived_or_independently_reproducible")
        self.assertIsNone(manifest["repeated_browser_capture_raw_sha256"])
        self.assertIsNone(manifest["repeated_browser_capture_response_bytes"])
        self.assertEqual(manifest["response_bytes"], len(response))
        self.assertEqual(manifest["response_sha256"], hashlib.sha256(response).hexdigest())
        records = json.loads(response, parse_float=Decimal)
        candidates = read_csv(REVIEW / "session-candidates.csv")
        self.assertEqual(len(records), 229)
        self.assertEqual(len(candidates), 229)
        original = {row["businessDate"]: row for row in records}
        self.assertEqual(len(original), 229)
        self.assertEqual(set(original), {row["date"] for row in candidates})
        for candidate in candidates:
            record = original[candidate["date"]]
            self.assertEqual(candidate["raw_sha256"], manifest["response_sha256"])
            self.assertEqual(candidate["review_status"], "PENDING_INDEPENDENT_REVIEW")
            self.assertLessEqual(date.fromisoformat(candidate["date"]), date(2026, 11, 27))
            for name, upstream in (("turnover_npr", "totalTurnover"), ("shares", "totalTradedShares"),
                                   ("transactions", "totalTransactions"), ("securities", "tradedScrips")):
                value = Decimal(candidate[name])
                self.assertEqual(value, record[upstream])
                self.assertGreater(value, 0)

    def test_review_inventory_covers_baseline_and_keeps_release_pending(self):
        manifest = json.loads((REVIEW / "manifest.json").read_bytes())
        for filename, digest in manifest["derived_files"].items():
            self.assertEqual(hashlib.sha256((REVIEW / filename).read_bytes()).hexdigest(), digest)
        baseline = read_csv(ROOT / "data/reference/nepse_session_calendar.csv")
        open_statuses = {"project_accepted_open", "verified_open", "verified_exceptional_open"}
        known_dates = {row["date"] for row in baseline}
        opens = {row["date"] for row in baseline if row["status"] in open_statuses}
        candidates = {row["date"] for row in read_csv(REVIEW / "session-candidates.csv")}
        self.assertTrue(candidates <= opens, "official summary candidates must belong to the accepted-open baseline")
        blockers = read_csv(REVIEW / "remaining-date-blockers.csv")
        self.assertEqual(len(blockers), 3401)
        blocker_dates = {row["date"] for row in blockers}
        self.assertTrue(blocker_dates <= known_dates)
        self.assertTrue(blocker_dates.isdisjoint(candidates))
        self.assertTrue(all(row["outstanding_requirement"] for row in blockers))
        self.assertEqual(manifest["canonical_admitted"], 0)
        self.assertEqual(manifest["independent_approved"], 0)
        self.assertFalse(manifest["production_ready"])

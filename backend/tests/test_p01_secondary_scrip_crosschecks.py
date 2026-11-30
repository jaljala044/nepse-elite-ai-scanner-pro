import csv
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE_PATH = ROOT / "docs/p01-recovery-20261130/secondary-scrip-session-crosschecks-2016-04-05_2016-09-04.json"
LEDGER_PATH = ROOT / "docs/p01-recovery-20261130/session_remaining.csv"


class P01SecondaryScripCrosscheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evidence = json.loads(EVIDENCE_PATH.read_text(encoding="utf-8"))
        with LEDGER_PATH.open(encoding="utf-8-sig", newline="") as handle:
            cls.ledger = {row["date"]: row for row in csv.DictReader(handle)}

    def test_secondary_crosschecks_never_promote_canonical_or_training_data(self):
        self.assertIs(self.evidence["canonical_admission"], False)
        self.assertIs(self.evidence["training_admission"], False)
        self.assertEqual(self.evidence["review_status"], "research_only_pending_independent_review")

    def test_2016_04_05_market_activity_is_distinct_from_skdbl_first_trade(self):
        day = self.evidence["dates"]["2016-04-05"]
        self.assertEqual(day["market_activity"], "corroborated_by_secondary_scrip_records")
        observed = {row["symbol"]: row for row in day["sources"] if row["publisher"] == "Sajilo Trading"}
        self.assertEqual(set(observed), {"SUBBL", "KCDBL", "BGDBL"})
        self.assertTrue(all(row["volume"] > 0 for row in observed.values()))
        self.assertNotIn("SKDBL", observed)
        self.assertIn("not an executed SKDBL contract", day["conclusion"])
        self.assertIn("SAPDBL/SKDBL identity", day["conclusion"])
        row = day["sharesansar_derived_archive"]["extracted_skdbl_row"]
        self.assertEqual(row, {"symbol": "SKDBL", "open_npr": 0, "high_npr": 316, "low_npr": 316,
                               "close_npr": 316, "volume_shares": 10, "turnover_npr": 3160,
                               "transactions": 1})
        self.assertEqual(day["sharesansar_derived_archive"]["repository_license"], "NOASSERTION")
        self.assertIn("not a NEPSE contract", day["conclusion"])
        self.assertEqual(
            self.ledger["2016-04-05"]["status"],
            "SECONDARY_SDKBL_AGGREGATE_TRADE_ROW_FOUND_PRIMARY_EXECUTION_PENDING",
        )

    def test_2016_09_04_adjacent_activity_does_not_admit_2016_09_03(self):
        day = self.evidence["dates"]["2016-09-03"]
        kdb = next(row for row in day["sources"] if row["symbol"] == "KDBL")
        self.assertEqual(kdb["date"], "2016-09-04")
        self.assertGreater(kdb["volume"], 0)
        self.assertIn("not a date-specific official closure", day["conclusion"])
        self.assertEqual(self.ledger["2016-09-03"]["status"], "PROPOSED_DATE_CORRECTION_PENDING")

    def test_indexed_extracts_are_not_misrepresented_as_raw_captures(self):
        rows = [
            row
            for day in self.evidence["dates"].values()
            for row in day["sources"]
            if row["publisher"] == "Sajilo Trading"
        ]
        self.assertTrue(rows)
        self.assertTrue(all("indexed page extract" in row["capture_status"] for row in rows))
        self.assertTrue(all(row["source_lineage"].startswith("unknown") for row in rows))


if __name__ == "__main__":
    unittest.main()

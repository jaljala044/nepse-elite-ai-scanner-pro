"""P138/P141: SAIL lifecycle provenance must reflect the primary NEPSE
security-classification record (tradingStartDate=2025-11-23,
permittedToTrade=Y), with the 2025-11-23 zero-contract floorsheet treated
as a verified zero-trade debut — not missing data and not a reason to
shift valid_from to the first executed trade (2025-11-24)."""
import csv
import json
import unittest
from pathlib import Path

from app.broker_lifecycle_gate import lifecycle_reason, load_lifecycle

ROOT = Path(__file__).resolve().parents[2]
LIFECYCLE_CSV = ROOT / "data/reference/nepse_equity_lifecycle_coverage_input_2026-11-26.csv"
CLASSIFICATION = ROOT / "data/evidence/raw/nepse/security-classification/2026-11-28/parsed-classification.json"


def sail_row():
    with LIFECYCLE_CSV.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["symbol"] == "SAIL":
                return row
    raise AssertionError("SAIL row missing from lifecycle register")


class SailRegisterProvenanceTests(unittest.TestCase):
    def test_valid_from_is_primary_verified_trading_start(self):
        row = sail_row()
        self.assertEqual(row["security_id"], "9301")
        self.assertEqual(row["valid_from"], "2025-11-23")
        self.assertEqual(row["valid_from_evidence_status"], "verified_primary_notice")
        self.assertIn("nepalstock.com.np/api/nots/security/classification",
                      row["valid_from_evidence_uri"])

    def test_register_matches_official_classification_capture(self):
        records = json.loads(CLASSIFICATION.read_text(encoding="utf-8"))
        official = [r for r in records if r.get("symbol") == "SAIL"]
        self.assertEqual(len(official), 1)
        rec = official[0]
        self.assertEqual(rec["id"], 9301)
        self.assertEqual(rec["permittedToTrade"], "Y")
        self.assertEqual(rec["tradingStartDate"][:10], "2025-11-23")
        # Register valid_from must equal the official trading-start date,
        # not the listing date and not the first-executed-trade date.
        self.assertEqual(sail_row()["valid_from"], rec["tradingStartDate"][:10])
        self.assertNotEqual(sail_row()["valid_from"], rec["listingDate"])

    def test_note_records_zero_trade_debut_not_missing_data(self):
        note = sail_row()["valid_from_evidence_note"].lower()
        self.assertIn("zero sail contracts", note)
        self.assertIn("zero-trade debut", note)
        self.assertIn("not missing data", note)
        self.assertIn("2025-11-24", note)  # first executed trades preserved


class SailLifecycleGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evidence = load_lifecycle()

    def reason(self, start, end):
        return lifecycle_reason("9301", "SAIL", start, end, self.evidence)

    def test_day_before_trading_start_excluded(self):
        # Primary tradingStartDate governs; any third-party earlier claim
        # cannot pull valid_from backwards.
        self.assertEqual(self.reason("2025-11-22", "2025-11-22"),
                         "before_reported_trading_start")

    def test_zero_trade_debut_session_is_in_scope(self):
        # 2025-11-23 had zero SAIL contracts but was a verified trading
        # session for the security — the gate must not treat it as
        # pre-listing history.
        self.assertEqual(self.reason("2025-11-23", "2025-11-23"),
                         "historical_identity_not_certified")

    def test_first_executed_trade_session_in_scope(self):
        self.assertEqual(self.reason("2025-11-24", "2025-11-24"),
                         "historical_identity_not_certified")

    def test_window_straddling_start_still_gated_by_start(self):
        # A window beginning before valid_from stays excluded even though
        # it ends after the debut.
        self.assertEqual(self.reason("2025-11-20", "2025-11-25"),
                         "before_reported_trading_start")


if __name__ == "__main__":
    unittest.main()

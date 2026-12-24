"""Synthetic investment research identity regressions; no trade authorization."""
import unittest
from app.investment_horizon import generate_investment_review


class InvestmentIdentitySecurityTests(unittest.TestCase):
    def snapshot(self):
        common = dict(symbol="NABIL", horizon="investment", status="verified",
                      trust_tier="authenticated_store", source_ids=["synthetic"],
                      coverage="1", reporting_period="FY2025",
                      published_at="2026-01-08T12:00:00Z",
                      available_at="2026-01-09T00:00:00Z",
                      fetched_at="2026-01-09T00:00:00Z",
                      source_payload_sha256="a" * 64)
        return dict(symbol="NABIL", as_of_date="2026-01-10",
                    fundamentals=dict(common, metrics={"eps": "10"}),
                    valuation=dict(common, metrics={"pe_ratio": "12"}))

    def review(self, snapshot=None, day="2026-01-10", stamp="2026-01-10T12:00:00Z"):
        result = generate_investment_review(
            self.snapshot() if snapshot is None else snapshot,
            as_of_date=day, as_of_timestamp=stamp)
        self.assertEqual(result["action"], "NO_TRADE")
        self.assertFalse(result["production_eligible"])
        self.assertFalse(result["actionable"])
        self.assertIsNone(result["probability"])
        return result

    def deny(self, snapshot, reason):
        result = self.review(snapshot)
        self.assertEqual(result["status"], "withheld")
        self.assertIn(reason, result["reasons"])

    def test_valid_matching_claims_remain_caller_attested(self):
        result = self.review()
        self.assertEqual(result["status"], "review_candidate")
        self.assertEqual(result["trust_summary"]["fundamentals_trust_tier"], "caller_attested")
        self.assertEqual(result["trust_summary"]["valuation_trust_tier"], "caller_attested")

    def test_invalid_symbol(self):
        for symbol in (None, "", "nabil", "../NABIL", 123):
            snapshot = self.snapshot()
            snapshot["symbol"] = symbol
            self.deny(snapshot, "invalid_snapshot_symbol")

    def test_fundamental_symbol_replay(self):
        snapshot = self.snapshot()
        snapshot["fundamentals"]["symbol"] = "NICA"
        self.deny(snapshot, "fundamentals_symbol_mismatch")

    def test_valuation_symbol_replay(self):
        snapshot = self.snapshot()
        snapshot["valuation"]["symbol"] = "NICA"
        self.deny(snapshot, "valuation_symbol_mismatch")

    def test_missing_evidence_symbol(self):
        snapshot = self.snapshot()
        del snapshot["valuation"]["symbol"]
        self.deny(snapshot, "valuation_symbol_mismatch")

    def test_horizon_replay(self):
        for name in ("fundamentals", "valuation"):
            snapshot = self.snapshot()
            snapshot[name]["horizon"] = "swing"
            self.deny(snapshot, name + "_horizon_mismatch")

    def test_future_cutoff(self):
        self.assertIn("invalid_as_of", self.review(day="2099-01-01",
                      stamp="2099-01-01T12:00:00Z")["reasons"])

    def test_nepal_date_boundary(self):
        stamp = "2026-01-09T18:15:00Z"
        self.assertEqual(self.review(stamp=stamp)["status"], "review_candidate")
        self.assertIn("invalid_as_of", self.review(day="2026-01-09", stamp=stamp)["reasons"])

    def test_malformed_snapshot_date(self):
        for value in (None, "invalid", [], "2026-02-30"):
            snapshot = self.snapshot()
            snapshot["as_of_date"] = value
            self.deny(snapshot, "snapshot_date_invalid")

    def test_future_snapshot_date(self):
        snapshot = self.snapshot()
        snapshot["as_of_date"] = "2026-01-11"
        self.deny(snapshot, "snapshot_after_cutoff")

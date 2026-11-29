import unittest

from app import main


class MainUniverseGateTests(unittest.TestCase):
    def test_universe_endpoint_exposes_281_secondary_candidates_not_canonical(self):
        result = main.universe()
        self.assertEqual(result["record_count"], 281)
        self.assertFalse(result["membership_authoritatively_verified"])
        self.assertFalse(result["promotion_allowed"])

    def test_mutual_fund_is_rejected_before_analysis(self):
        result = main.scan(main.ScanRequest(symbols=["NICEF"]))
        item = result["results"][0]
        self.assertEqual(item["status"], "out_of_scope")
        self.assertFalse(item["eligibility"]["eligible"])
        self.assertEqual(item["signals"], [])
        self.assertEqual(item["metrics"], {})

    def test_microfinance_mf_suffix_does_not_exclude_equity_candidates(self):
        universe = main.universe()
        for symbol, security_id in (("SWMF", "706"), ("NMBMF", "704")):
            with self.subTest(symbol=symbol):
                self.assertIn(symbol, universe["symbols"])
                self.assertEqual(main.EQUITY_UNIVERSE["security_ids_by_symbol"][symbol], security_id)
        result = main.scan(main.ScanRequest(symbols=["SWMF", "NMBMF"]))
        self.assertEqual({item["symbol"] for item in result["results"]}, {"SWMF", "NMBMF"})
        for item in result["results"]:
            self.assertNotEqual(item["status"], "out_of_scope")
        self.assertFalse(universe["promotion_allowed"])

    def test_unknown_symbol_is_rejected_before_analysis(self):
        result = main.scan(main.ScanRequest(symbols=["NOTREAL"]))
        self.assertEqual(result["results"][0]["status"], "out_of_scope")



    def test_market_health_endpoint_fails_closed_without_production_sources(self):
        result = main.market_health()
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["regime"], "unknown")
        self.assertEqual(result["trading_posture"], "preserve_capital")
        self.assertIsNone(result["market_health_score"])
        self.assertEqual(result["coverage_pct"], 0.0)
        self.assertEqual(result["action"], "PRESERVE_CAPITAL")
        self.assertFalse(result["readiness"]["production_source_store_connected"])
        self.assertEqual(
            set(result["missing_components"]),
            {"trend", "breadth", "turnover", "sector_participation", "volatility"},
        )

    def test_market_health_readiness_does_not_claim_authoritative_sector_membership(self):
        result = main.market_health()
        self.assertEqual(
            result["readiness"]["verified_sector_membership"],
            "not_authoritatively_verified",
        )
        self.assertIsNone(result["probability"])

if __name__ == "__main__":
    unittest.main()

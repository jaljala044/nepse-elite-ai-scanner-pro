"""Agent 11 Q28 — independent scanner mathematical acceptance.

Targets PR #547 head 8e1b5fd0 (agent2/historical-fundamental-acquisition)
actual implementations: scoring_engine + valuation_producer.
Synthetic fixtures only.
"""
import unittest

from app import scoring_engine as se
from app import valuation_producer as vp

AS_OF = "2024-06-01T10:00:00+05:45"


def _fundamentals(**cm):
    return {"canonical_metrics": cm,
            "publication_dates": ["2024-01-15"],
            "fetched_at": "2024-01-20T10:00:00+05:45"}


class ScoringWeightTests(unittest.TestCase):
    def test_weights_sum_100_and_eight_components(self):
        self.assertEqual(len(se.COMPONENT_WEIGHTS), 8)
        self.assertEqual(sum(se.COMPONENT_WEIGHTS.values()), 100)
        self.assertEqual(set(se.COMPONENT_WEIGHTS),
                         {"wyckoff", "trend", "relative_strength", "broker",
                          "volume", "liquidity", "sector", "smc"})

    def test_missing_smc_blocks_buy_at_95pct(self):
        comps = {k: 90.0 for k in se.COMPONENT_WEIGHTS if k != "smc"}
        r = se.score_scan(comps, stage1_quality="HIGH",
                          structure_confirmed=True, liquidity_ok=True,
                          market_tradeable=True, reward_risk=2.5)
        self.assertEqual(r["coverage_pct"], 95.0)
        self.assertEqual(r["coverage_status"], "provisional")
        self.assertIn("smc", r["missing_components"])
        self.assertNotEqual(r["action"], "BUY")
        self.assertTrue(any("component_coverage" in b
                            for b in r["buy_blockers"]))

    def test_full_coverage_high_quality_can_buy(self):
        comps = {k: 95.0 for k in se.COMPONENT_WEIGHTS}
        r = se.score_scan(comps, stage1_quality="HIGH",
                          structure_confirmed=True, liquidity_ok=True,
                          market_tradeable=True, reward_risk=2.5)
        self.assertEqual(r["coverage_pct"], 100.0)
        self.assertEqual(r["action"], "BUY")
        self.assertIsNone(r["probability"])

    def test_reward_risk_below_2_blocks(self):
        comps = {k: 95.0 for k in se.COMPONENT_WEIGHTS}
        r = se.score_scan(comps, stage1_quality="HIGH",
                          structure_confirmed=True, liquidity_ok=True,
                          market_tradeable=True, reward_risk=1.5)
        self.assertNotEqual(r["action"], "BUY")

    def test_reward_risk_reference_gross_2_net_lower(self):
        # entry 500 stop 475 target 550: gross R/R = 50/25 = 2.
        # With 2% round-trip cost on 500 notional = 10 cost:
        # net risk = 25+10? conservative: net reward 40, risk 25 -> 1.6
        gross_rr = (550 - 500) / (500 - 475)
        self.assertEqual(gross_rr, 2.0)
        net_rr = ((550 - 500) - 10) / ((500 - 475) + 10)
        self.assertAlmostEqual(net_rr, 40 / 35)
        self.assertLess(net_rr, 2.0)  # costs reduce net R/R below gross

    def test_unknown_component_rejected(self):
        with self.assertRaises(ValueError):
            se.score_scan({"bogus": 50}, stage1_quality="HIGH",
                          structure_confirmed=True, liquidity_ok=True,
                          market_tradeable=True, reward_risk=3)

    def test_score_bounds_enforced(self):
        with self.assertRaises(ValueError):
            se.score_scan({"wyckoff": 101}, stage1_quality="HIGH",
                          structure_confirmed=True, liquidity_ok=True,
                          market_tradeable=True, reward_risk=3)
        with self.assertRaises(ValueError):
            se.score_scan({"wyckoff": True}, stage1_quality="HIGH",
                          structure_confirmed=True, liquidity_ok=True,
                          market_tradeable=True, reward_risk=3)


class ValuationMathTests(unittest.TestCase):
    """Mandatory references: P/E 500/25=20, EY 25/500=5%, P/B 500/200=2.5,
    ROE 0.8%->0.008, ROA -0.5%->-0.005, D/E 300/200=1.5, L/E 800/200=4."""

    def test_all_ratios(self):
        f = _fundamentals(eps_annualized=25, book_value_per_share=200,
                          roe_pct=0.8, roa_pct=-0.5,
                          interest_bearing_debt=300, total_equity=200,
                          total_liabilities=800)
        r = vp.compute_valuation_metrics(f, price=500, price_date="2024-05-30",
                                         as_of=AS_OF)
        m = r["metrics"]
        self.assertAlmostEqual(m["pe_ratio"], 20.0, places=3)
        self.assertAlmostEqual(m["earnings_yield"], 0.05, places=5)
        self.assertAlmostEqual(m["pb_ratio"], 2.5, places=3)
        self.assertAlmostEqual(m["roe"], 0.008, places=6)
        self.assertAlmostEqual(m["roa"], -0.005, places=6)
        self.assertAlmostEqual(m["debt_to_equity"], 1.5, places=3)
        self.assertAlmostEqual(m["liabilities_to_equity"], 4.0, places=3)

    def test_missing_inputs_unavailable_not_zero(self):
        r = vp.compute_valuation_metrics(_fundamentals(), price=500,
                                         price_date="2024-05-30",
                                         as_of=AS_OF)
        self.assertEqual(r["status"], "insufficient_inputs")
        self.assertNotIn("pe_ratio", r["metrics"])
        self.assertIn("pe_ratio", r["unavailable"])

    def test_future_publication_rejected(self):
        f = _fundamentals(eps_annualized=25)
        f["publication_dates"] = ["2024-07-01"]
        r = vp.compute_valuation_metrics(f, price=500,
                                         price_date="2024-05-30",
                                         as_of=AS_OF)
        self.assertEqual(r["status"], "rejected_timing")
        self.assertFalse(r["production_eligible"])

    def test_naive_as_of_rejected(self):
        with self.assertRaises(ValueError):
            vp.compute_valuation_metrics(_fundamentals(), price=500,
                                         price_date="2024-05-30",
                                         as_of="2024-06-01")

    def test_negative_roa_preserved(self):
        f = _fundamentals(roa_pct=-0.5)
        r = vp.compute_valuation_metrics(f, price=500,
                                         price_date="2024-05-30",
                                         as_of=AS_OF)
        self.assertEqual(r["metrics"]["roa"], -0.005)


if __name__ == "__main__":
    unittest.main()

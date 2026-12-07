"""Agent 11 — independent verification of the V3.1 eight-component
scoring model (scoring_engine.score_scan / build_component_scores).

Mandatory weights under test:
  wyckoff 25, trend(Minervini) 25, relative_strength 15, broker 10,
  volume/VSA 10, liquidity 5, sector 5, smc 5  -> total 100.
Deterministic fixtures only; no upstream evidence fabricated.
"""
import sys
import unittest

sys.path.insert(0, ".")
from app import scoring_engine as se  # noqa: E402

ALL_KEYS = ["wyckoff", "trend", "relative_strength", "broker",
            "volume", "liquidity", "sector", "smc"]
WEIGHTS = {"wyckoff": 25, "trend": 25, "relative_strength": 15,
           "broker": 10, "volume": 10, "liquidity": 5, "sector": 5,
           "smc": 5}


def comps(**over):
    base = {k: 100.0 for k in ALL_KEYS}
    base.update(over)
    return base


def buy_kwargs(**over):
    kw = dict(stage1_quality="HIGH", structure_confirmed=True,
              liquidity_ok=True, market_tradeable=True,
              reward_risk=2.5, hard_blocks=[])
    kw.update(over)
    return kw


class WeightIntegrityTests(unittest.TestCase):
    def test_weights_exact_and_sum_100(self):
        self.assertEqual(se.COMPONENT_WEIGHTS, WEIGHTS)
        self.assertEqual(se.TOTAL_WEIGHT, 100)

    def test_exact_weighted_calculation(self):
        c = comps(wyckoff=80, trend=60, relative_strength=40,
                  broker=100, volume=20, liquidity=100, sector=0,
                  smc=100)
        # 80*25+60*25+40*15+100*10+20*10+100*5+0*5+100*5 = 6300 /100
        r = se.score_scan(c, **buy_kwargs())
        self.assertEqual(r["composite_score"], 63.0)
        self.assertEqual(r["coverage_pct"], 100.0)
        self.assertEqual(r["coverage_status"], "complete")

    def test_partial_coverage_normalizes_over_available(self):
        c = comps(smc=None)
        # all remaining components are 100 -> composite stays 100;
        # coverage drops to 95% and gates BUY regardless of score.
        r = se.score_scan(c, **buy_kwargs())
        self.assertEqual(r["available_weight"], 95)
        self.assertEqual(r["composite_score"], 100.0)
        self.assertEqual(r["coverage_pct"], 95.0)
        self.assertEqual(r["coverage_status"], "provisional")
        self.assertIn("smc", r["missing_components"])
        self.assertNotEqual(r["action"], "BUY")

    def test_partial_coverage_weighted_math(self):
        # wyckoff=80, all others 100, smc=None:
        # available weight = 25+25+15+10+10+5+5 = 95
        # weighted = 80*25 + 100*70 = 9000 -> 9000/95 = 94.7368
        c = comps(wyckoff=80, smc=None)
        r = se.score_scan(c, **buy_kwargs())
        self.assertAlmostEqual(r["composite_score"], 94.74, places=2)

    def test_zero_weight_component_impossible(self):
        # every component carries positive weight; no free riders
        for w in se.COMPONENT_WEIGHTS.values():
            self.assertGreater(w, 0)


class ComponentBoundsTests(unittest.TestCase):
    def test_out_of_range_rejected(self):
        for bad in (-0.1, 100.1, 101, -1):
            with self.assertRaises(ValueError):
                se.score_scan(comps(wyckoff=bad), **buy_kwargs())

    def test_non_finite_rejected(self):
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                se.score_scan(comps(trend=bad), **buy_kwargs())

    def test_bool_rejected(self):
        with self.assertRaises(ValueError):
            se.score_scan(comps(broker=True), **buy_kwargs())

    def test_string_numeric_accepted_float(self):
        r = se.score_scan(comps(volume="50"), **buy_kwargs())
        self.assertEqual(r["component_scores"]["volume"], 50.0)

    def test_non_numeric_rejected(self):
        with self.assertRaises(ValueError):
            se.score_scan(comps(sector="high"), **buy_kwargs())

    def test_boundary_values_accepted(self):
        r = se.score_scan(comps(wyckoff=0, smc=100), **buy_kwargs())
        self.assertEqual(r["component_scores"]["wyckoff"], 0.0)

    def test_unknown_component_rejected(self):
        with self.assertRaises(ValueError):
            se.score_scan(comps(unknown_score=50), **buy_kwargs())


class CoverageAndRatingTests(unittest.TestCase):
    def test_coverage_thresholds(self):
        # drop liquidity(5)+sector(5)+smc(5) -> 85% provisional
        c = comps(liquidity=None, sector=None, smc=None)
        r = se.score_scan(c, **buy_kwargs())
        self.assertEqual(r["coverage_status"], "provisional")
        # drop volume(10)+liquidity(5)+sector(5)+smc(5) -> 75% insufficient
        c2 = comps(volume=None, liquidity=None, sector=None, smc=None)
        r2 = se.score_scan(c2, **buy_kwargs())
        self.assertEqual(r2["coverage_status"], "insufficient")
        self.assertTrue(r2["rating"].startswith("Unrated"))

    def test_rating_band_boundaries(self):
        # composite exactly on each floor
        cases = [(95, "Elite Opportunity"), (90, "Potential Market Leader"),
                 (85, "Strong Buy Candidate"), (80, "Buy Watchlist"),
                 (70, "Developing Setup"), (60, "Monitor"), (0, "Ignore")]
        for score, label in cases:
            self.assertEqual(se.rating_for(score), label)
        self.assertEqual(se.rating_for(79.99), "Developing Setup")
        self.assertEqual(se.rating_for(84.99), "Buy Watchlist")
        self.assertEqual(se.rating_for(None), "Unrated")

    def test_missing_never_imputed_zero(self):
        # wyckoff=None must not count as 0 in weighted total; coverage
        # drops but remaining components still count at full weight
        c = comps(wyckoff=None)
        r = se.score_scan(c, **buy_kwargs())
        # available weight 75; all others 100 -> composite 100
        self.assertEqual(r["composite_score"], 100.0)
        self.assertEqual(r["available_weight"], 75)


class BuyGateRestrictionTests(unittest.TestCase):
    """A high score must never bypass missing evidence/restrictions."""

    def test_perfect_score_buys_when_all_gates_pass(self):
        r = se.score_scan(comps(), **buy_kwargs())
        self.assertEqual(r["composite_score"], 100.0)
        self.assertEqual(r["action"], "BUY")
        self.assertEqual(r["buy_blockers"], [])

    def test_high_score_blocked_by_missing_component(self):
        r = se.score_scan(comps(smc=None), **buy_kwargs())
        self.assertEqual(r["composite_score"], 100.0)
        self.assertNotEqual(r["action"], "BUY")
        self.assertIn("component_coverage_provisional",
                      r["buy_blockers"])

    def test_high_score_blocked_by_low_stage1(self):
        for q in ("MEDIUM", "LOW", "UNKNOWN"):
            r = se.score_scan(comps(),
                              **buy_kwargs(stage1_quality=q))
            self.assertNotEqual(r["action"], "BUY")
            self.assertIn(f"stage1_quality_{q.lower()}",
                          r["buy_blockers"])

    def test_high_score_blocked_by_liquidity(self):
        r = se.score_scan(comps(), **buy_kwargs(liquidity_ok=False))
        self.assertEqual(r["composite_score"], 100.0)
        self.assertNotEqual(r["action"], "BUY")
        self.assertIn("liquidity_not_verified", r["buy_blockers"])

    def test_high_score_blocked_by_market_regime(self):
        r = se.score_scan(comps(),
                          **buy_kwargs(market_tradeable=False))
        self.assertNotEqual(r["action"], "BUY")
        self.assertIn("market_not_tradeable", r["buy_blockers"])

    def test_high_score_blocked_by_structure(self):
        r = se.score_scan(comps(),
                          **buy_kwargs(structure_confirmed=False))
        self.assertNotEqual(r["action"], "BUY")
        self.assertIn("structure_not_confirmed", r["buy_blockers"])

    def test_reward_risk_below_2_blocks_buy(self):
        for rr in (None, 0, 1.99, 1.0):
            r = se.score_scan(comps(), **buy_kwargs(reward_risk=rr))
            self.assertNotEqual(r["action"], "BUY")
            self.assertIn("reward_risk_below_2R_or_unavailable",
                          r["buy_blockers"])

    def test_hard_blocks_force_no_trade(self):
        for block in ("distribution_warning", "false_breakout_risk",
                      "corporate_action_restriction", "pending_announcement"):
            r = se.score_scan(comps(),
                              **buy_kwargs(hard_blocks=[block]))
            self.assertEqual(r["action"], "NO_TRADE")
            self.assertIn(f"hard_block:{block}", r["buy_blockers"])

    def test_composite_below_60_no_trade(self):
        c = comps(wyckoff=0, trend=0, relative_strength=0, broker=0,
                  volume=0, liquidity=0, sector=0, smc=0)
        r = se.score_scan(c, **buy_kwargs())
        self.assertEqual(r["action"], "NO_TRADE")

    def test_mid_score_waits(self):
        c = comps(wyckoff=70, trend=70, relative_strength=70, broker=70,
                  volume=70, liquidity=70, sector=70, smc=70)
        r = se.score_scan(c, **buy_kwargs())
        self.assertEqual(r["composite_score"], 70.0)
        self.assertEqual(r["action"], "WAIT")
        self.assertEqual(r["rating"], "Developing Setup")


class ProbabilitySuppressionTests(unittest.TestCase):
    def test_probability_never_estimated(self):
        r = se.score_scan(comps(), **buy_kwargs())
        self.assertIsNone(r["probability"])
        self.assertIn("not a calibrated probability",
                      r["probability_note"])


class RankingStabilityTests(unittest.TestCase):
    def test_identical_inputs_identical_output(self):
        c = comps(wyckoff=73.5, trend=81.25, relative_strength=66.0,
                  broker=90, volume=55.5, liquidity=100, sector=40,
                  smc=88.8)
        r1 = se.score_scan(c, **buy_kwargs())
        r2 = se.score_scan(dict(c), **buy_kwargs())
        self.assertEqual(r1, r2)

    def test_score_monotonic_in_component(self):
        lo = se.score_scan(comps(broker=10), **buy_kwargs())
        hi = se.score_scan(comps(broker=90), **buy_kwargs())
        self.assertGreater(hi["composite_score"], lo["composite_score"])
        # broker weight is 10 -> delta 80*10/100 = 8.0 exactly
        self.assertAlmostEqual(
            hi["composite_score"] - lo["composite_score"], 8.0, places=2)


class InputValidationTests(unittest.TestCase):
    def test_components_must_be_dict(self):
        with self.assertRaises(ValueError):
            se.score_scan([("wyckoff", 50)], **buy_kwargs())

    def test_stage1_quality_enum(self):
        with self.assertRaises(ValueError):
            se.score_scan(comps(), **buy_kwargs(stage1_quality="HIGH!"))

    def test_flags_must_be_bool(self):
        with self.assertRaises(ValueError):
            se.score_scan(comps(),
                          **buy_kwargs(liquidity_ok="yes"))

    def test_reward_risk_negative_rejected(self):
        with self.assertRaises(ValueError):
            se.score_scan(comps(), **buy_kwargs(reward_risk=-0.5))

    def test_reward_risk_nan_rejected(self):
        with self.assertRaises(ValueError):
            se.score_scan(comps(),
                          **buy_kwargs(reward_risk=float("nan")))

    def test_hard_blocks_must_be_nonblank_strings(self):
        with self.assertRaises(ValueError):
            se.score_scan(comps(), **buy_kwargs(hard_blocks=["  "]))
        with self.assertRaises(ValueError):
            se.score_scan(comps(), **buy_kwargs(hard_blocks=[None]))


if __name__ == "__main__":
    unittest.main()

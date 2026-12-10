import unittest

from app.scoring_engine import COMPONENT_WEIGHTS, RATING_BANDS, score_scan, score_feature_bundle


FULL = {
    "wyckoff": 90,
    "trend": 92,
    "relative_strength": 88,
    "broker": 80,
    "volume": 85,
    "liquidity": 90,
    "sector": 80,
    "smc": 90,
}


def evaluate(components=None, **overrides):
    args = {
        "stage1_quality": "HIGH",
        "structure_confirmed": True,
        "liquidity_ok": True,
        "market_tradeable": True,
        "reward_risk": 2.5,
        "hard_blocks": [],
    }
    args.update(overrides)
    return score_scan(FULL if components is None else components, **args)


class ScoringEngineTests(unittest.TestCase):
    def test_weights_sum_to_one_hundred(self):
        self.assertEqual(sum(COMPONENT_WEIGHTS.values()), 100)

    def test_complete_high_quality_confirmed_setup_can_buy(self):
        result = evaluate()
        self.assertEqual(result["coverage_pct"], 100)
        self.assertEqual(result["coverage_status"], "complete")
        self.assertEqual(result["action"], "BUY")
        self.assertIsNone(result["probability"])

    def test_missing_component_is_not_neutral_and_blocks_buy(self):
        components = dict(FULL, broker=None)
        result = evaluate(components)
        self.assertEqual(result["coverage_pct"], 90)
        self.assertEqual(result["coverage_status"], "provisional")
        self.assertIn("broker", result["missing_components"])
        self.assertTrue(result["rating"].startswith("Provisional"))
        self.assertEqual(result["action"], "WAIT")

    def test_low_coverage_is_no_trade(self):
        result = evaluate({"wyckoff": 80, "trend": 80})
        self.assertEqual(result["coverage_pct"], 50)
        self.assertEqual(result["action"], "NO_TRADE")
        self.assertEqual(result["composite_score"], 80.0)
        self.assertTrue(result["rating"].startswith("Unrated"))

    def test_score_normalizes_only_over_available_weights(self):
        result = evaluate({"wyckoff": 80, "trend": 100})
        self.assertEqual(result["composite_score"], 90)
        self.assertEqual(result["available_weight"], 50)

    def test_ignore_rating_band_is_no_trade(self):
        result = evaluate({name: 50 for name in FULL})
        self.assertEqual(result["rating"], "Ignore")
        self.assertEqual(result["action"], "NO_TRADE")

    def test_monitor_rating_band_remains_wait(self):
        result = evaluate({name: 65 for name in FULL})
        self.assertEqual(result["rating"], "Monitor")
        self.assertEqual(result["action"], "WAIT")

    def test_low_stage1_quality_never_buys(self):
        self.assertEqual(evaluate(stage1_quality="LOW")["action"], "NO_TRADE")

    def test_medium_stage1_quality_waits(self):
        self.assertEqual(evaluate(stage1_quality="MEDIUM")["action"], "WAIT")

    def test_unconfirmed_structure_waits(self):
        self.assertEqual(evaluate(structure_confirmed=False)["action"], "WAIT")

    def test_illiquidity_waits(self):
        self.assertEqual(evaluate(liquidity_ok=False)["action"], "WAIT")

    def test_untradeable_market_waits(self):
        self.assertEqual(evaluate(market_tradeable=False)["action"], "WAIT")

    def test_reward_risk_below_two_blocks_buy(self):
        result = evaluate(reward_risk=1.99)
        self.assertEqual(result["action"], "WAIT")
        self.assertIn("reward_risk_below_2R_or_unavailable", result["buy_blockers"])

    def test_hard_block_forces_no_trade(self):
        result = evaluate(hard_blocks=["distribution_confirmed"])
        self.assertEqual(result["action"], "NO_TRADE")

    def test_invalid_component_score_rejected(self):
        with self.assertRaises(ValueError):
            evaluate(dict(FULL, trend=101))

    def test_boolean_component_score_rejected(self):
        with self.assertRaises(ValueError):
            evaluate(dict(FULL, trend=True))

    def test_unknown_component_rejected(self):
        with self.assertRaises(ValueError):
            evaluate(dict(FULL, momentum=99))

    def test_invalid_reward_risk_rejected(self):
        with self.assertRaises(ValueError):
            evaluate(reward_risk=float("nan"))

    def test_every_rating_boundary(self):
        for index, (floor, label) in enumerate(RATING_BANDS):
            with self.subTest(floor=floor):
                result = evaluate({name: floor for name in FULL})
                self.assertEqual(result["rating"], label)
                if floor:
                    below = evaluate({name: floor - 0.001 for name in FULL})
                    self.assertEqual(below["rating"], RATING_BANDS[index + 1][1])
                    self.assertLess(below["decision_score"], floor)
                    self.assertEqual(below["composite_score"], floor)

    def test_buy_threshold_not_rounded_up(self):
        result = evaluate({name: 79.999 for name in FULL})
        self.assertEqual(result["composite_score"], 80)
        self.assertLess(result["decision_score"], 80)
        self.assertEqual(result["action"], "WAIT")

    def test_reward_risk_threshold_not_rounded_up(self):
        result = evaluate(reward_risk=1.9999)
        self.assertEqual(result["reward_risk"], 2)
        self.assertLess(result["decision_reward_risk"], 2)
        self.assertEqual(result["action"], "WAIT")
        self.assertEqual(evaluate(reward_risk=2)["action"], "BUY")

    def test_all_256_component_availability_patterns(self):
        names = list(COMPONENT_WEIGHTS)
        for mask in range(256):
            with self.subTest(mask=mask):
                supplied = {name: 90 for i, name in enumerate(names) if mask & (1 << i)}
                weight = sum(COMPONENT_WEIGHTS[name] for name in supplied)
                result = evaluate(supplied)
                self.assertEqual(result["coverage_pct"], weight)
                self.assertEqual(result["available_weight"], weight)
                self.assertEqual(result["missing_components"],
                                 [name for name in names if name not in supplied])
                self.assertEqual(result["decision_score"], 90 if weight else None)
                self.assertEqual(result["action"], "BUY" if weight == 100 else
                                 "WAIT" if weight >= 80 else "NO_TRADE")

    def test_zero_is_observed_not_missing(self):
        result = evaluate(dict(FULL, smc=0))
        self.assertEqual(result["coverage_pct"], 100)
        self.assertEqual(result["component_scores"]["smc"], 0)
        self.assertNotIn("smc", result["missing_components"])

    def test_experimental_smc_remains_excluded(self):
        features = {name: {"status": "observed", "score": 90} for name in FULL}
        features["smc"]["status"] = "experimental_only"
        result = score_feature_bundle(features, stage1_quality="HIGH",
                                      structure_confirmed=True, liquidity_ok=True,
                                      market_tradeable=True, reward_risk=3)
        self.assertEqual(result["coverage_pct"], 95)
        self.assertIsNone(result["component_scores"]["smc"])
        self.assertEqual(result["action"], "WAIT")

    def test_all_buy_prerequisites_independently_block(self):
        for changes in ({"stage1_quality": "MEDIUM"},
                        {"structure_confirmed": False}, {"liquidity_ok": False},
                        {"market_tradeable": False}, {"reward_risk": None},
                        {"hard_blocks": ["distribution_confirmed"]}):
            with self.subTest(changes=changes):
                result = evaluate({name: 100 for name in FULL}, **changes)
                self.assertNotEqual(result["action"], "BUY")
                self.assertTrue(result["buy_blockers"])

    def test_nonfinite_and_negative_inputs(self):
        for value in (float("inf"), float("-inf"), float("nan"), -1):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    evaluate(dict(FULL, trend=value))
                with self.assertRaises(ValueError):
                    evaluate(reward_risk=value)


if __name__ == "__main__":
    unittest.main()

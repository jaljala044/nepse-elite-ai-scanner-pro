import unittest

from app.decision_engine import evaluate_all_horizons, evaluate_horizon


class DecisionEngineTests(unittest.TestCase):
    def setUp(self):
        self.stage1 = {
            "eligible": True, "data_quality": "HIGH", "identity_valid": True,
            "session_valid": True, "source_valid": True,
            "corporate_actions_clear": True, "point_in_time_valid": True,
            "liquidity_pass": True, "market_tradeable": True,
            "stage2_calibration_approved": True,
        }
        self.stage2 = {
            "components": {
                "wyckoff": 80, "minervini": 85, "relative_strength": 82,
                "broker_footprint": 75, "volume_vsa": 80, "liquidity": 90,
                "sector": 70, "smc": 80,
            },
            "structure": {
                "confirmed_by_horizon": {"SWING": True},
                "entry_trigger": {"SWING": "retest_confirmed"},
            },
        }
        self.plan = {
            "entry_low": 100, "entry_high": 102, "stop_loss": 96,
            "targets": {"t1": 114, "t2": 120, "t3": None},
            "evidence_refs": ["chart:abc"],
        }

    def test_missing_structure_confirmation_fails_closed(self):
        result = evaluate_horizon("TEST", "SWING", self.stage1,
                                  {"components": self.stage2["components"],
                                   "structure": {}},
                                  self.plan, ["ohlcv:1"])
        self.assertEqual(result["action"], "NO_TRADE")
        self.assertIn("horizon_specific_structure_confirmation_missing", result["reasons"])

    def test_confirmed_retest_can_buy_with_two_to_one_rr(self):
        result = evaluate_horizon("TEST", "SWING", self.stage1, self.stage2,
                                  self.plan, ["ohlcv:1", "stage2:1"])
        self.assertEqual(result["action"], "BUY")
        self.assertEqual(result["subtype"], "BUY_AFTER_RETEST")
        self.assertEqual(result["reward_risk"], 2.0)

    def test_unapproved_stage2_calibration_blocks_buy_and_hides_levels(self):
        stage1 = dict(self.stage1)
        stage1["stage2_calibration_approved"] = False
        result = evaluate_horizon(
            "TEST", "SWING", stage1, self.stage2, self.plan,
            ["ohlcv:1", "stage2:1"],
        )
        self.assertEqual(result["action"], "NO_TRADE")
        self.assertIn("stage2_calibration_not_approved", result["reasons"])
        self.assertIsNone(result["entry_zone"])
        self.assertIsNone(result["stop_loss"])
        self.assertIsNone(result["targets"]["t1"])

    def test_missing_stage1_evidence_never_buys(self):
        result = evaluate_horizon("TEST", "SWING", {"eligible": False},
                                  self.stage2, self.plan, ["ohlcv:1"])
        self.assertEqual(result["action"], "NO_TRADE")
        self.assertEqual(result["confidence"], "LOW")

    def test_horizons_are_independent(self):
        plans = {key: self.plan for key in ("T+2", "SWING", "POSITIONAL", "INVESTMENT")}
        results = evaluate_all_horizons("TEST", self.stage1, self.stage2,
                                        plans, ["ohlcv:1", "stage2:1"])
        self.assertEqual(results["SWING"]["action"], "BUY")
        self.assertNotEqual(results["T+2"]["action"], "BUY")


    def test_targets_must_be_strictly_increasing(self):
        bad_plan = dict(self.plan)
        bad_plan["targets"] = {"t1": 114, "t2": 112, "t3": 130}
        result = evaluate_horizon("TEST", "SWING", self.stage1, self.stage2,
                                  bad_plan, ["ohlcv:1", "stage2:1"])
        self.assertEqual(result["action"], "NO_TRADE")
        self.assertIsNone(result["entry_zone"])

    def test_malformed_level_evidence_reference_container_fails_closed(self):
        bad_plan = dict(self.plan)
        bad_plan["evidence_refs"] = "not-a-list"
        result = evaluate_horizon("TEST", "SWING", self.stage1, self.stage2,
                                  bad_plan, ["ohlcv:1", "stage2:1"])
        self.assertEqual(result["action"], "NO_TRADE")
        self.assertIn("malformed_level_evidence_references", result["reasons"])

    def test_missing_high_risk_components_cannot_produce_buy_or_opportunity_grade(self):
        for missing in ("broker_footprint", "liquidity", "sector"):
            with self.subTest(missing=missing):
                components = dict(self.stage2["components"])
                components.pop(missing)
                stage2 = {
                    "components": components,
                    "score": 100,  # caller-supplied aggregate must be ignored
                    "structure": self.stage2["structure"],
                }
                result = evaluate_horizon(
                    "TEST", "SWING", self.stage1, stage2, self.plan,
                    ["ohlcv:1", "stage2:1"],
                )
                self.assertEqual(result["action"], "NO_TRADE")
                self.assertIn("all_eight_stage2_components_required_for_trade_decision",
                              result["reasons"])
                self.assertNotIn("Strong Buy Candidate", result["rating"])
                self.assertIn("Descriptive only", result["rating"])

    def test_full_component_coverage_never_claims_uncalibrated_opportunity_grade(self):
        result = evaluate_horizon(
            "TEST", "SWING", self.stage1, self.stage2, self.plan,
            ["ohlcv:1", "stage2:1"],
        )
        self.assertNotIn("Strong Buy Candidate", result["rating"])
        self.assertIn("uncalibrated", result["rating"])

    def test_mixed_type_general_evidence_refs_fail_closed(self):
        result = evaluate_horizon(
            "TEST", "SWING", self.stage1, self.stage2, self.plan,
            ["ohlcv:1", 123],
        )
        self.assertEqual(result["action"], "NO_TRADE")
        self.assertIn("malformed_stage_evidence_references", result["reasons"])

    def test_no_trade_does_not_report_high_confidence(self):
        stage2 = {"components": self.stage2["components"], "structure": {}}
        result = evaluate_horizon("TEST", "SWING", self.stage1, stage2,
                                  self.plan, ["ohlcv:1", "stage2:1"])
        self.assertEqual(result["action"], "NO_TRADE")
        self.assertEqual(result["confidence"], "LOW")


    def test_unapproved_corporate_action_gate_suppresses_all_levels(self):
        stage1 = dict(self.stage1)
        stage1["corporate_actions_clear"] = False
        result = evaluate_horizon("TEST", "SWING", stage1, self.stage2,
                                  self.plan, ["ohlcv:1", "stage2:1"])
        self.assertEqual(result["action"], "NO_TRADE")
        self.assertIsNone(result["entry_zone"])
        self.assertIsNone(result["stop_loss"])
        self.assertIsNone(result["targets"]["t1"])
        self.assertIsNone(result["reward_risk"])

    def test_malformed_general_evidence_refs_are_not_split_into_characters(self):
        result = evaluate_horizon("TEST", "SWING", self.stage1, self.stage2,
                                  self.plan, "ohlcv:1")
        self.assertEqual(result["action"], "NO_TRADE")
        self.assertIn("malformed_stage_evidence_references", result["reasons"])

    def test_distribution_triggers_sell_for_existing_holder(self):
        stage2 = dict(self.stage2)
        stage2["structure"] = {"distribution_confirmed": True}
        result = evaluate_horizon("TEST", "SWING", self.stage1, stage2,
                                  self.plan, ["ohlcv:1"], holding=True)
        self.assertEqual(result["action"], "SELL")
        self.assertEqual(result["subtype"], "SELL_NOW")

    def test_malformed_entry_trigger_type_fails_closed_without_exception(self):
        stage2 = {"components": self.stage2["components"],
                  "structure": {"confirmed_by_horizon": {"SWING": True},
                                "entry_trigger": {"SWING": {"bad": "type"}}}}
        result = evaluate_horizon("TEST", "SWING", self.stage1, stage2,
                                  self.plan, ["ohlcv:1", "stage2:1"])
        self.assertEqual(result["action"], "NO_TRADE")
        self.assertIn("entry_trigger_not_confirmed", result["reasons"])

    def test_raw_score_threshold_is_checked_before_rounding(self):
        components = {name: 69.999 for name in self.stage2["components"]}
        stage2 = {"components": components,
                  "structure": self.stage2["structure"]}
        result = evaluate_horizon("TEST", "SWING", self.stage1, stage2,
                                  self.plan, ["ohlcv:1", "stage2:1"])
        self.assertEqual(result["score"], 70.0)
        self.assertEqual(result["action"], "NO_TRADE")
        self.assertIn("score_below_developing_setup_threshold", result["reasons"])
        self.assertIsNone(result["entry_zone"])

    def test_raw_reward_risk_threshold_is_checked_before_rounding(self):
        plan = dict(self.plan)
        plan["targets"] = {"t1": 113.999, "t2": None, "t3": None}
        result = evaluate_horizon("TEST", "SWING", self.stage1, self.stage2,
                                  plan, ["ohlcv:1", "stage2:1"])
        self.assertEqual(result["reward_risk"], None)
        self.assertEqual(result["action"], "NO_TRADE")
        self.assertIn("conservative_t1_reward_risk_below_2_to_1", result["reasons"])
        self.assertIsNone(result["entry_zone"])

    def test_sell_requires_all_eight_components(self):
        stage2 = {"components": {"wyckoff": 80},
                  "structure": {"distribution_confirmed": True}}
        result = evaluate_horizon("TEST", "SWING", self.stage1, stage2,
                                  self.plan, ["ohlcv:1"], holding=True)
        self.assertEqual(result["action"], "NO_TRADE")
        self.assertIn("all_eight_stage2_components_required_for_trade_decision",
                      result["reasons"])

    def test_horizon_scoped_exit_only_sells_affected_horizon(self):
        stage2 = {"components": self.stage2["components"],
                  "structure": {"exit_by_horizon": {
                      "SWING": {"invalidation_triggered": True}
                  }}}
        plans = {key: self.plan for key in ("T+2", "SWING", "POSITIONAL", "INVESTMENT")}
        results = evaluate_all_horizons("TEST", self.stage1, stage2, plans,
                                        ["ohlcv:1", "stage2:1"], holding=True)
        self.assertEqual(results["SWING"]["action"], "SELL")
        self.assertNotEqual(results["T+2"]["action"], "SELL")
        self.assertNotEqual(results["POSITIONAL"]["action"], "SELL")
        self.assertNotEqual(results["INVESTMENT"]["action"], "SELL")

    def test_no_trade_with_valid_plan_does_not_publish_trade_levels(self):
        stage2 = {"components": self.stage2["components"],
                  "structure": {"confirmed_by_horizon": {"SWING": True},
                                "entry_trigger": {"SWING": "pullback"}}}
        plan = dict(self.plan)
        plan["targets"] = {"t1": 113.999, "t2": None, "t3": None}
        result = evaluate_horizon("TEST", "SWING", self.stage1, stage2,
                                  plan, ["ohlcv:1", "stage2:1"])
        self.assertEqual(result["action"], "NO_TRADE")
        self.assertIsNone(result["entry_zone"])
        self.assertIsNone(result["stop_loss"])
        self.assertIsNone(result["targets"]["t1"])


if __name__ == "__main__":
    unittest.main()

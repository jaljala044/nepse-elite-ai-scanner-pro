"""Synthetic regressions for the ported V3.1 research boundary."""
import unittest
from unittest.mock import patch

from app.scoring_engine import COMPONENT_WEIGHTS
from app.v31_orchestrator import (
    HORIZONS, build_horizon_screen, evaluate_candidate,
    evaluate_reviewed_candidate,
)

CUTOFF = "2025-07-28T12:00:00+00:00"


class TestV31Boundary(unittest.TestCase):
    def test_original_weights(self):
        self.assertEqual(COMPONENT_WEIGHTS, {
            "wyckoff": 25, "trend": 25, "relative_strength": 15,
            "broker": 10, "volume": 10, "liquidity": 5,
            "sector": 5, "smc": 5,
        })

    def test_missing_evidence_all_horizons(self):
        for horizon in HORIZONS:
            with self.subTest(horizon=horizon):
                result = evaluate_candidate({"symbol": "NABIL"},
                                            horizon=horizon, decision_time=CUTOFF)
                self.assertEqual(result["horizon_action"], "NO_TRADE")
                self.assertFalse(result["buy_authorized"])
                self.assertIsNone(result["score"])
                self.assertIsNone(result["trade_plan"])

    def test_forged_caller_flags(self):
        candidate = dict(symbol="NABIL", stage1_quality="HIGH",
                         structure_confirmed=True, liquidity_ok=True,
                         market_tradeable=True, require_authenticated=False,
                         feature_bundle={k: {"status": "observed", "score": 100}
                                         for k in COMPONENT_WEIGHTS})
        result = evaluate_candidate(candidate, horizon="swing", decision_time=CUTOFF)
        self.assertEqual(result["horizon_action"], "NO_TRADE")
        self.assertFalse(result["buy_authorized"])
        self.assertIsNone(result["score"])

    def test_symbol_override(self):
        result = evaluate_candidate(
            {"symbol": "NABIL", "horizon_inputs": {"swing": {"symbol": "NICA"}}},
            horizon="swing", decision_time=CUTOFF)
        self.assertEqual(result["symbol"], "NABIL")

    def test_future_cutoff(self):
        with self.assertRaises(ValueError):
            evaluate_candidate({}, horizon="swing", decision_time="9998-01-01T00:00:00Z")

    def test_naive_cutoff(self):
        with self.assertRaises(ValueError):
            evaluate_candidate({}, horizon="swing", decision_time="2025-07-28T12:00:00")

    def test_invalid_horizon(self):
        with self.assertRaises(ValueError):
            evaluate_candidate({}, horizon="invalid", decision_time=CUTOFF)

    def test_withheld_never_ranked(self):
        result = build_horizon_screen({"NABIL": {}, "NICA": None}, decision_time=CUTOFF)
        self.assertEqual(result["symbols_scored"], 0)
        self.assertEqual(result["symbols_withheld"], 2)
        self.assertEqual(result["ranked"], [])
        self.assertEqual(result["top_20"], [])
        self.assertEqual(result["top_10_watchlist"], [])
        self.assertEqual(result["top_5_profiles"], [])
        for row in result["per_symbol"].values():
            self.assertEqual(set(row["horizons"]), set(HORIZONS))
            self.assertTrue(all(h["horizon_action"] == "NO_TRADE"
                                for h in row["horizons"].values()))

    @patch("app.reviewed_risk_snapshot.evaluate_reviewed_risk_snapshot")
    def test_reviewed_projection_freezes_unexpected_buy(self, evaluate):
        evaluate.return_value = {
            "reason": "synthetic", "named_gate_research": {},
            "evidence": [], "decision": "BUY", "buy_authorized": True,
            "production_eligible": True, "reviewer_keys": "private",
        }
        result = evaluate_reviewed_candidate(symbol="NABIL", horizon="swing",
                                             decision_cutoff=CUTOFF, record_ids=[])
        self.assertEqual(result["decision"], "NO_TRADE")
        self.assertFalse(result["buy_authorized"])
        self.assertFalse(result["production_eligible"])
        self.assertNotIn("reviewer_keys", result)

    @patch("app.reviewed_risk_snapshot.evaluate_reviewed_risk_snapshot")
    def test_exact_selector_forwarding(self, evaluate):
        evaluate.return_value = {"reason": "synthetic", "named_gate_research": {},
                                 "evidence": []}
        ids = ["a" * 64]
        evaluate_reviewed_candidate(symbol="NABIL", horizon="positional",
                                    decision_cutoff=CUTOFF, record_ids=ids)
        evaluate.assert_called_once_with(symbol="NABIL", horizon="positional",
                                         decision_cutoff=CUTOFF, record_ids=ids)

    def test_candidate_cutoff_overflow_denied(self):
        for stamp in ("0001-01-01T00:00:00+01:00", "9999-12-31T23:59:59-01:00"):
            with self.subTest(stamp=stamp):
                with self.assertRaises(ValueError):
                    evaluate_candidate({}, horizon="swing", decision_time=stamp)

    def test_screen_cutoff_overflow_denied(self):
        for stamp in ("0001-01-01T00:00:00+01:00", "9999-12-31T23:59:59-01:00"):
            with self.subTest(stamp=stamp):
                with self.assertRaises(ValueError):
                    build_horizon_screen({}, decision_time=stamp)

    def test_empty_screen_future_cutoff_denied(self):
        with self.assertRaisesRegex(ValueError, "future_decision_time"):
            build_horizon_screen({}, decision_time="9998-01-01T00:00:00Z")

    def test_populated_screen_future_cutoff_denied(self):
        with self.assertRaisesRegex(ValueError, "future_decision_time"):
            build_horizon_screen({"NABIL": {}}, decision_time="9998-01-01T00:00:00Z")

    def test_invalid_sector_classification_does_not_crash_screen(self):
        for classification in ([], {}, None, True, 1):
            with self.subTest(classification=classification):
                result = build_horizon_screen(
                    {"NABIL": {"sector": "Banks"}}, decision_time=CUTOFF,
                    sector_rotation={"status": "observed", "sectors": {
                        "Banks": {"classification": classification}}})
                self.assertEqual(result["symbols_withheld"], 1)
                self.assertEqual(result["top_20"], [])
                self.assertFalse(result["buy_authorized"])

    def test_malformed_risk_mapping_with_sector_context(self):
        for evidence in (1, True, "invalid", [1], None):
            with self.subTest(evidence=evidence):
                result = evaluate_candidate(
                    {"symbol": "NABIL", "risk_evidence": evidence},
                    horizon="swing", decision_time=CUTOFF,
                    sector_evidence={"status": "observed", "value": "leading"})
                self.assertEqual(result["status"], "withheld")
                self.assertFalse(result["risk_gates"]["trusted_eligible"])
                self.assertIsNone(result["score"])

    def test_sector_context_cannot_elevate_trust(self):
        result = evaluate_candidate(
            {"symbol": "NABIL"}, horizon="swing", decision_time=CUTOFF,
            sector_evidence={"status": "verified", "value": "leading",
                             "trust_tier": "authenticated_store",
                             "available_at": "2025-07-28T11:00:00+00:00"})
        self.assertIn(
            "sector_participation_caller_attested_not_trusted",
            result["risk_gates"]["gates"]["sector_participation"]["detail"])
        self.assertFalse(result["risk_gates"]["trusted_eligible"])
        self.assertFalse(result["buy_authorized"])

    def test_valid_utc_equivalent_cutoffs_remain_withheld(self):
        for stamp in (CUTOFF, "2025-07-28T17:45:00+05:45"):
            result = evaluate_candidate({}, horizon="swing", decision_time=stamp)
            self.assertEqual(result["horizon_action"], "NO_TRADE")
            self.assertIsNone(result["score"])

    @patch("app.v31_orchestrator.generate_investment_review")
    @patch("app.v31_orchestrator.evaluate_risk_gates")
    def test_investment_review_uses_nepal_date(self, gates, review):
        # Synthetic branch coverage only: never a real eligibility proof.
        gates.return_value = {"eligible": True, "trusted_eligible": True,
                              "hard_blocks": [], "gates": {}}
        review.return_value = {"status": "withheld", "reasons": ["synthetic"]}
        result = evaluate_candidate({"symbol": "NABIL"}, horizon="investment",
                                    decision_time="2025-07-28T18:15:00Z")
        self.assertEqual(review.call_args.kwargs["as_of_date"], "2025-07-29")
        self.assertEqual(review.call_args.args[0]["as_of_date"], "2025-07-29")
        self.assertFalse(result["buy_authorized"])

    def test_malformed_candidate_keeps_other_symbols_independent(self):
        result = build_horizon_screen({"NABIL": [], "NICA": {}}, decision_time=CUTOFF)
        nica_alone = build_horizon_screen({"NICA": {}}, decision_time=CUTOFF)
        self.assertEqual(result["symbols_withheld"], 2)
        self.assertEqual(
            result["per_symbol"]["NICA"]["horizons"],
            nica_alone["per_symbol"]["NICA"]["horizons"],
            "a malformed candidate must not replace a valid symbol's own evaluation",
        )
        for horizon in ("t_plus_2", "swing", "positional", "investment"):
            self.assertIn(
                "evaluation_error:candidate_not_object",
                result["per_symbol"]["NABIL"]["horizons"][horizon]["reasons"],
            )
        for row in result["per_symbol"].values():
            for horizon in HORIZONS:
                self.assertEqual(row["horizons"][horizon]["horizon_action"], "NO_TRADE")
                self.assertFalse(row["horizons"][horizon]["buy_authorized"])

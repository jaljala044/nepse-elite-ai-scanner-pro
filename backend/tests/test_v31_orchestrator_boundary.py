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

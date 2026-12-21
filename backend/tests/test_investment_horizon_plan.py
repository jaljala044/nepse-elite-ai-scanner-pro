import unittest

from app.investment_horizon_plan import investment_plan, HORIZON


def _full_evidence(**over):
    ev = {
        "fundamentals": {"status": "verified", "summary": "profitable"},
        "long_term_trend": {"status": "verified", "direction": "up",
                            "window_sessions": 252},
        "valuation": {"status": "verified", "metric": "PE",
                      "vs_own_history": "fair"},
        "corporate_actions": {"status": "verified_clear"},
        "support_resistance": {"status": "verified", "zones": [
            {"kind": "support", "low": 90, "high": 100,
             "evidence_dates": ["2025-01-01"]},
            {"kind": "resistance", "low": 140, "high": 150,
             "evidence_dates": ["2025-01-01"]},
        ]},
    }
    ev.update(over)
    return ev


class InvestmentHorizonPlanTests(unittest.TestCase):
    def test_fully_evidenced_plan(self):
        out = investment_plan(_full_evidence(), decision_session="2026-12-05")
        self.assertEqual(out["horizon"], "investment")
        self.assertEqual(out["plan_status"], "research_plan")
        self.assertEqual(out["entry_accumulation_range"],
                         {"low": 90, "high": 100,
                          "basis": "verified_support_zone"})
        self.assertEqual(out["structural_invalidation"]["price"], 90)
        self.assertEqual(out["exit_objectives"][0]["kind"], "resistance_zone")
        # mid entry 95, risk 5, reward ~47.5 -> rr ~9.5
        self.assertIsNotNone(out["reward_risk"])
        self.assertEqual(out["action"], "NO_TRADE")
        self.assertFalse(out["production_approved"])
        self.assertEqual(out["data_quality"]["coverage_pct"], 100.0)

    def test_missing_component_stays_unavailable(self):
        ev = _full_evidence()
        del ev["valuation"]
        out = investment_plan(ev)
        self.assertEqual(out["plan_status"], "evidence_incomplete")
        self.assertIn("valuation", out["unsupported"])
        self.assertIsNone(out["entry_accumulation_range"])
        self.assertEqual(out["data_quality"]["coverage_pct"], 80.0)

    def test_unverified_status_not_admitted(self):
        ev = _full_evidence()
        ev["fundamentals"] = {"status": "unverified"}
        out = investment_plan(ev)
        self.assertEqual(out["plan_status"], "evidence_incomplete")

    def test_short_trend_window_rejected(self):
        ev = _full_evidence()
        ev["long_term_trend"]["window_sessions"] = 20  # swing-scale
        out = investment_plan(ev)
        self.assertEqual(out["plan_status"], "evidence_incomplete")
        self.assertIn("long_term_trend_window", out["unsupported"])

    def test_corporate_action_restrictions_block(self):
        ev = _full_evidence()
        ev["corporate_actions"] = {"status": "verified",
                                   "restrictions": ["suspended_until_2027"]}
        out = investment_plan(ev)
        self.assertEqual(out["plan_status"], "restricted")
        self.assertIsNone(out["entry_accumulation_range"])

    def test_no_verified_zones_no_geometry(self):
        ev = _full_evidence()
        ev["support_resistance"] = {"status": "verified", "zones": [
            {"kind": "support", "low": 90, "high": 100}]}
        out = investment_plan(ev, decision_session="2026-12-05")
        self.assertEqual(out["plan_status"], "evidence_incomplete")
        self.assertIn("support_resistance_zones", out["unsupported"])

    def test_downtrend_flagged_not_hidden(self):
        ev = _full_evidence()
        ev["long_term_trend"]["direction"] = "down"
        out = investment_plan(ev, decision_session="2026-12-05")
        self.assertEqual(out["regime_warning"], "long_term_downtrend")
        self.assertEqual(out["plan_status"], "research_plan")

    def test_malformed_zone_bounds_unavailable(self):
        ev = _full_evidence()
        ev["support_resistance"]["zones"] = [
            {"kind": "support", "low": 100, "high": 90},  # inverted
            {"kind": "resistance", "low": 140, "high": 150}]
        out = investment_plan(ev, decision_session="2026-12-05")
        self.assertEqual(out["plan_status"], "evidence_incomplete")

    def test_none_and_garbage_input(self):
        for bad in (None, "x", [], 42):
            out = investment_plan(bad)
            self.assertEqual(out["plan_status"], "evidence_incomplete")
            self.assertEqual(out["action"], "NO_TRADE")

    def test_malformed_zone_entries_are_unavailable(self):
        ev = _full_evidence()
        ev["support_resistance"]["zones"] = [None]
        out = investment_plan(ev, decision_session="2026-12-05")
        self.assertEqual(out["plan_status"], "evidence_incomplete")
        self.assertIn("support_resistance_zones", out["unsupported"])

    def test_latest_verified_support_band_is_selected_without_union(self):
        ev = _full_evidence()
        ev["support_resistance"]["zones"] = [
            {"kind": "support", "low": 90, "high": 100,
             "evidence_dates": ["2025-01-01"]},
            {"kind": "support", "low": 110, "high": 120,
             "evidence_dates": ["2026-01-01"]},
            {"kind": "resistance", "low": 140, "high": 150,
             "evidence_dates": ["2026-01-01"]},
        ]
        out = investment_plan(ev, decision_session="2026-06-01")
        self.assertEqual(out["entry_accumulation_range"]["low"], 110)
        self.assertEqual(out["entry_accumulation_range"]["high"], 120)

    def test_future_zone_evidence_is_not_used(self):
        ev = _full_evidence()
        ev["support_resistance"]["zones"] = [
            {"kind": "support", "low": 90, "high": 100,
             "evidence_dates": ["2027-01-01"]},
            {"kind": "resistance", "low": 140, "high": 150,
             "evidence_dates": ["2027-01-01"]},
        ]
        out = investment_plan(ev, decision_session="2026-12-05")
        self.assertEqual(out["plan_status"], "evidence_incomplete")

    def test_decision_session_is_required_and_validated(self):
        self.assertIn("decision_session_required",
                      investment_plan(_full_evidence())["unsupported"])
        self.assertIn("decision_session_invalid",
                      investment_plan(_full_evidence(),
                                      decision_session="not-a-date")["unsupported"])

    def test_no_short_term_assumptions(self):
        out = investment_plan(_full_evidence(), decision_session="2026-12-05")
        # no stop-loss percentages, no session-count holds, no
        # short-term horizon leakage
        self.assertNotIn("stop_pct", str(out))
        self.assertEqual(out["horizon_sessions"], [126, 504])


if __name__ == "__main__":
    unittest.main()

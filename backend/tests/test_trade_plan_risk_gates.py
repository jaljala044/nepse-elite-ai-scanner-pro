"""Trade-plan, risk-gate and investment-horizon module tests."""
import unittest
from datetime import date
from decimal import Decimal

from app.trade_plan import build_trade_plan
from app.risk_gates import evaluate_risk_gates
from app.investment_horizon import generate_investment_review


def _plan(**overrides):
    plan = {
        "entry_zone": {"low": "100", "high": "102"},
        "structural_stop": "95",
        "targets": [{"price": "115", "kind": "resistance"},
                    {"price": "125", "kind": "resistance"},
                    {"price": "140", "kind": "resistance"}],
        "add_on_zone": {"low": "103", "high": "105"},
        "support_levels": ["90"],
        "resistance_levels": ["115", "130"],
        "buy_side_liquidity": ["120", "135"],
        "sell_side_liquidity": ["95", "85"],
        "invalidation_conditions": ["close_below_stop"],
        "evidence": {"level_status": "inferred_chart_level",
                     "evidence_dates": ["2026-01-01", "2026-01-02"]},
    }
    plan.update(overrides)
    return plan


class TradePlanTests(unittest.TestCase):
    def test_plan_ready_with_geometry_and_costs(self):
        result = build_trade_plan(
            _plan(), horizon="swing", eligible=True,
            cost_model={"commission_pct": "0.1", "slippage_pct": "0.2"},
            sizing={"equity": "1000000", "risk_pct": "1"},
            liquidity_participation_cap_pct=Decimal("5"))
        self.assertEqual(result["status"], "plan_ready")
        plan = result["plan"]
        self.assertEqual(len(plan["objectives"]), 3)
        self.assertEqual(plan["objectives"][0]["label"], "T1")
        self.assertGreater(
            Decimal(plan["gross_reward_risk_first_target"]), Decimal("2"))
        self.assertIsNotNone(plan["cost_adjusted_reward_risk"])
        self.assertEqual(plan["position_sizing"]["status"], "computed")
        self.assertTrue(result["research_only"])
        self.assertFalse(result["production_eligible"])

    def test_ineligible_and_missing_inputs_unavailable(self):
        self.assertEqual(build_trade_plan(
            _plan(), horizon="swing", eligible=False)["status"],
            "eligibility_unverified")
        self.assertEqual(build_trade_plan(
            {}, horizon="swing", eligible=True)["status"], "unavailable")
        self.assertEqual(build_trade_plan(
            _plan(), horizon="investment", eligible=True)["status"],
            "unavailable")

    def test_invalid_geometry_and_provenance_rejected(self):
        bad_stop = _plan(structural_stop="200")
        self.assertEqual(build_trade_plan(
            bad_stop, horizon="swing", eligible=True)["status"],
            "unavailable")
        no_evidence = _plan(evidence={"level_status": "verified_order_book",
                                      "evidence_dates": ["2026-01-01"]})
        self.assertEqual(build_trade_plan(
            no_evidence, horizon="swing", eligible=True)["status"],
            "unavailable")
        no_invalidation = _plan(invalidation_conditions=[])
        self.assertEqual(build_trade_plan(
            no_invalidation, horizon="swing", eligible=True)["status"],
            "unavailable")

    def test_low_reward_risk_and_missing_cost_model(self):
        tight = _plan(targets=[{"price": "103"}])
        self.assertEqual(build_trade_plan(
            tight, horizon="swing", eligible=True)["status"],
            "insufficient_reward_risk")
        result = build_trade_plan(_plan(), horizon="swing", eligible=True)
        self.assertEqual(result["status"], "plan_ready")
        self.assertIsNone(result["plan"]["cost_adjusted_reward_risk"])
        self.assertEqual(result["plan"]["cost_model_status"], "unavailable")
        self.assertEqual(result["plan"]["position_sizing"]["status"],
                         "unavailable")


class _Ev:
    @staticmethod
    def item(status="verified", **kw):
        base = {"status": status, "source_ids": ["src-1"],
                "coverage": "1.0", "available_at": "2026-01-01T00:00:00Z"}
        base.update(kw)
        return base


class RiskGateTests(unittest.TestCase):
    def _clear_evidence(self):
        return {
            "market_regime": _Ev.item(value="bull"),
            "sector_participation": _Ev.item(
                value="leading_or_improving",
                excess_return="0.05"),
            "candidate_classification": _Ev.item(
                value="early_accumulation_candidate"),
            "late_stage_advance": _Ev.item(value=False),
            "false_breakout": _Ev.item(value=False),
            "relative_strength": _Ev.item(value="0.03"),
            "reward_risk": _Ev.item(value="2.5"),
            "position_concentration_pct": _Ev.item(value="5"),
            "corporate_action_status": _Ev.item(value="clear"),
            "data_freshness": _Ev.item(value=date.today().isoformat()),
            "chronology_status": _Ev.item(value="verified"),
            "quarantine_status": _Ev.item(value="clean"),
            "broker_identity_status": _Ev.item(value="verified"),
            "execution_constraints": _Ev.item(value="clear"),
            "liquidity": _Ev.item(value={"turnover": "5000000",
                                         "spread_pct": "1.0"}),
        }

    def test_all_clear_is_eligible(self):
        result = evaluate_risk_gates(self._clear_evidence(), horizon="swing")
        self.assertTrue(result["eligible"])
        self.assertEqual(result["hard_blocks"], [])
        self.assertTrue(result["research_only"])

    def test_missing_evidence_blocks_fail_closed(self):
        result = evaluate_risk_gates({}, horizon="swing")
        self.assertFalse(result["eligible"])
        self.assertIn("market_regime", result["hard_blocks"])
        self.assertIn("quarantined_records", result["hard_blocks"])

    _GATE_NAMES = {
        "candidate_classification": "distribution_risk",
        "position_concentration_pct": "position_concentration",
        "corporate_action_status": "corporate_action_uncertainty",
        "data_freshness": "stale_or_invalid_data",
        "chronology_status": "unresolved_chronology",
        "quarantine_status": "quarantined_records",
        "broker_identity_status": "unsupported_broker_identity",
        "execution_constraints": "execution_settlement",
        "liquidity": "illiquidity",
    }

    def test_each_blocking_condition(self):
        cases = [
            ("market_regime", _Ev.item(value="distribution")),
            ("sector_participation", _Ev.item(value="lagging")),
            ("candidate_classification",
             _Ev.item(value="distribution_risk_candidate")),
            ("false_breakout", _Ev.item(value=True)),
            ("relative_strength", _Ev.item(value="-0.01")),
            ("reward_risk", _Ev.item(value="1.5")),
            ("position_concentration_pct", _Ev.item(value="25")),
            ("corporate_action_status", _Ev.item(value="unresolved")),
            ("chronology_status", _Ev.item(value="file_order_only")),
            ("quarantine_status", _Ev.item(value="quarantined")),
            ("execution_constraints", _Ev.item(value="restricted")),
            ("liquidity", _Ev.item(
                value={"turnover": "10000", "spread_pct": "5"})),
        ]
        for name, item in cases:
            with self.subTest(gate=name):
                evidence = self._clear_evidence()
                evidence[name] = item
                result = evaluate_risk_gates(evidence, horizon="positional")
                self.assertFalse(result["eligible"])
                self.assertIn(self._GATE_NAMES.get(name, name),
                              result["hard_blocks"])

    def test_unverified_status_is_unavailable_not_pass(self):
        evidence = self._clear_evidence()
        evidence["market_regime"] = _Ev.item(status="provisional",
                                             value="bull")
        result = evaluate_risk_gates(evidence, horizon="swing")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["gates"]["market_regime"]["status"],
                         "unavailable")

    def test_investment_requires_fundamental_evidence(self):
        result = evaluate_risk_gates(self._clear_evidence(),
                                     horizon="investment")
        self.assertFalse(result["eligible"])
        self.assertIn("fundamental_valuation_evidence",
                      result["hard_blocks"])
        evidence = self._clear_evidence()
        evidence["fundamental_evidence"] = _Ev.item()
        result = evaluate_risk_gates(evidence, horizon="investment")
        self.assertTrue(result["eligible"])

    def test_bad_inputs_rejected(self):
        with self.assertRaises(ValueError):
            evaluate_risk_gates({}, horizon="bogus")
        with self.assertRaises(ValueError):
            evaluate_risk_gates({}, horizon="swing",
                                minimum_reward_risk=Decimal("1"))


class InvestmentReviewTests(unittest.TestCase):
    def _snapshot(self, **overrides):
        snap = {
            "symbol": "NABIL",
            "as_of_date": "2026-01-02",
            "fundamentals": _Ev.item(value="quality"),
            "valuation": _Ev.item(value="undervalued"),
        }
        snap.update(overrides)
        return snap

    def test_missing_fundamentals_withheld(self):
        result = generate_investment_review(
            {"symbol": "NABIL"}, as_of_date="2026-01-02",
            as_of_timestamp="2026-01-02T12:00:00+00:00")
        self.assertEqual(result["status"], "withheld")
        self.assertEqual(result["action"], "NO_TRADE")
        self.assertIn("fundamentals_evidence_missing",
                      result["reasons"])
        self.assertIn("valuation_evidence_missing", result["reasons"])

    def test_unverified_evidence_withheld(self):
        result = generate_investment_review(
            self._snapshot(fundamentals=_Ev.item(status="provisional")),
            as_of_date="2026-01-02",
            as_of_timestamp="2026-01-02T12:00:00+00:00")
        self.assertEqual(result["status"], "withheld")
        self.assertIn("fundamentals_not_verified", result["reasons"])

    def test_verified_evidence_research_review_only(self):
        result = generate_investment_review(
            self._snapshot(), as_of_date="2026-01-02",
            as_of_timestamp="2026-01-02T12:00:00+00:00")
        self.assertEqual(result["status"], "review_candidate")
        self.assertEqual(result["action"], "RESEARCH_REVIEW_ONLY")
        self.assertNotEqual(result["action"], "BUY")
        self.assertTrue(result["research_only"])
        self.assertFalse(result["production_eligible"])

    def test_technical_momentum_alone_insufficient(self):
        result = generate_investment_review(
            self._snapshot(technical=_Ev.item(value="strong_uptrend")),
            as_of_date="2026-01-02",
            as_of_timestamp="2026-01-02T12:00:00+00:00")
        # fundamentals+valuation present here; check technical is ignored
        self.assertEqual(result["status"], "review_candidate")
        result2 = generate_investment_review(
            {"symbol": "NABIL", "technical": _Ev.item()},
            as_of_date="2026-01-02",
            as_of_timestamp="2026-01-02T12:00:00+00:00")
        self.assertEqual(result2["status"], "withheld")


if __name__ == "__main__":
    unittest.main()

"""V3.1 final scanner mathematics acceptance (T03 cases A-E)."""
import unittest
from decimal import Decimal

from app.risk_gates import evaluate_risk_gates
from app.scoring_engine import COMPONENT_WEIGHTS, score_scan, TOTAL_WEIGHT
from app.trade_plan import build_trade_plan

AS_OF = "2026-12-02T10:30:00+00:00"
FRESH = "2026-12-01T00:00:00+00:00"


class _Ev:
    @staticmethod
    def item(status="verified", trust="caller_attested", **kw):
        base = {"status": status, "trust_tier": trust,
                "available_at": FRESH,
                "source_ids": ["test"], "coverage": "1.0"}
        base.update(kw)
        return base


def _clear_evidence(**overrides):
    evidence = {
        "market_regime": _Ev.item(value="bull"),
        "sector_participation": _Ev.item(
            value="leading_or_improving", excess_return="0.05"),
        "candidate_classification": _Ev.item(
            value="early_accumulation_candidate"),
        "late_stage_advance": _Ev.item(value=False),
        "false_breakout": _Ev.item(value=False),
        "relative_strength": _Ev.item(value="0.03"),
        "reward_risk": _Ev.item(value="2.5"),
        "position_concentration_pct": _Ev.item(value="5"),
        "corporate_action_status": _Ev.item(value="clear"),
        "data_freshness": _Ev.item(value=FRESH),
        "chronology_status": _Ev.item(value="verified"),
        "quarantine_status": _Ev.item(value="clean"),
        "broker_identity_status": _Ev.item(value="verified"),
        "execution_constraints": _Ev.item(value="clear"),
        "liquidity": _Ev.item(value={"turnover": "5000000",
                                     "spread_pct": "1.0"}),
    }
    evidence.update(overrides)
    return evidence


def _plan(**overrides):
    plan = {
        "entry_zone": {"low": "499", "high": "500"},
        "structural_stop": "475",
        "targets": [{"price": "550", "kind": "resistance",
                     "rationale": "t1"}],
        "exit_zone": {"low": "540", "high": "560"},
        "invalidation_conditions": ["close_below_stop"],
        "evidence": {"level_status": "inferred_chart_level",
                     "evidence_dates": ["2026-11-30"]},
    }
    plan.update(overrides)
    return plan


class ComponentWeightTests(unittest.TestCase):
    def test_mandatory_weights_sum_100(self):
        self.assertEqual(COMPONENT_WEIGHTS, {
            "wyckoff": 25, "trend": 25, "relative_strength": 15,
            "broker": 10, "volume": 10, "liquidity": 5,
            "sector": 5, "smc": 5})
        self.assertEqual(TOTAL_WEIGHT, 100)

    def test_case_b_missing_component_reduces_coverage(self):
        components = {k: 80 for k in COMPONENT_WEIGHTS}
        del components["smc"]
        result = score_scan(
            components, stage1_quality="HIGH",
            structure_confirmed=True, liquidity_ok=True,
            market_tradeable=True, reward_risk=2.5)
        self.assertEqual(result["coverage_pct"], 95.0)
        self.assertEqual(result["coverage_status"], "provisional")
        self.assertIn("Provisional", result["rating"])
        self.assertEqual(result["action"], "WAIT")
        self.assertIn("smc", result["missing_components"])


class TradePlanMathTests(unittest.TestCase):
    def test_case_a_gross_and_net_reward_risk(self):
        # entry 500, stop 475 -> risk 25; target 550 -> reward 50; RR 2.0
        result = build_trade_plan(
            _plan(), horizon="swing", eligible=True, as_of=AS_OF,
            cost_model={"commission_pct": "0.1", "slippage_pct": "0.2"})
        self.assertEqual(result["status"], "plan_ready")
        p = result["plan"]
        self.assertEqual(p["gross_reward_risk_first_target_at_worst_entry"],
                         "2.0")
        # Costs must reduce net R:R below gross.
        net = p["cost_adjusted_reward_risk_first_target"]
        self.assertLess(float(net), 2.0)

    def test_gross_rr_below_two_rejected(self):
        result = build_trade_plan(
            _plan(targets=[{"price": "540", "kind": "resistance"}]),
            horizon="swing", eligible=True, as_of=AS_OF)
        self.assertEqual(result["status"], "insufficient_reward_risk")


class RiskGateAcceptanceTests(unittest.TestCase):
    def _eval(self, evidence, **kw):
        return evaluate_risk_gates(evidence, horizon="swing",
                                   as_of=AS_OF, **kw)

    def test_case_c_missing_chronology_blocks(self):
        evidence = _clear_evidence()
        del evidence["chronology_status"]
        result = self._eval(evidence)
        self.assertFalse(result["eligible"])
        self.assertTrue(result["hard_blocks"])

    def test_case_d_inadequate_liquidity_blocks(self):
        evidence = _clear_evidence(
            liquidity=_Ev.item(value={"turnover": "1000",
                                      "spread_pct": "9.0"}))
        result = self._eval(evidence)
        self.assertFalse(result["eligible"])

    def test_case_e_incomplete_market_health_blocks(self):
        evidence = _clear_evidence(
            market_regime=_Ev.item(value="unknown",
                                   status="insufficient_evidence"))
        result = self._eval(evidence)
        self.assertFalse(result["eligible"])

    def test_clear_evidence_eligible_research_only(self):
        result = self._eval(_clear_evidence())
        self.assertTrue(result["eligible"])
        self.assertFalse(result["trusted_eligible"])
        self.assertTrue(result["research_only"])


if __name__ == "__main__":
    unittest.main()

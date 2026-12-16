"""Synthetic research trade-plan boundary regressions; never authorize orders."""
import unittest
from decimal import Decimal

from app.trade_plan import build_trade_plan, _cost_fractions


class TradePlanBuilderTests(unittest.TestCase):
    def plan(self, **changes):
        value = {
            "entry_zone": {"low": "100", "high": "100"},
            "structural_stop": "90",
            "targets": ["120", "130", "140"],
            "invalidation_conditions": ["daily close below 90"],
            "evidence": {
                "level_status": "inferred_chart_level",
                "evidence_dates": ["2026-01-09"],
            },
        }
        value.update(changes)
        return value

    def build(self, plan=None, **kwargs):
        return build_trade_plan(
            self.plan() if plan is None else plan,
            horizon="swing", eligible=True,
            as_of="2026-01-10T12:00:00Z", **kwargs,
        )

    def test_decimal_reward_risk_rejects_value_below_two(self):
        result = self.build(self.plan(targets=["119.999999999999999"]))
        self.assertEqual(result["status"], "insufficient_reward_risk")

    def test_extreme_finite_reward_risk_is_serialized_without_infinity(self):
        result = self.build(self.plan(targets=["1e1000000"]))
        self.assertEqual(result["status"], "plan_ready")
        ratio = result["plan"]["gross_reward_risk_first_target_at_worst_entry"]
        self.assertNotIn("inf", ratio.lower())
        self.assertTrue(ratio.startswith("1E+") or ratio.startswith("1E"))

    def test_cost_cap_is_checked_in_percent_units_before_division(self):
        self.assertIn("out_of_range", _cost_fractions({
            "commission_pct": "10.000000000000000000000000001",
            "slippage_pct": "1",
        }))
        self.assertIn("out_of_range", _cost_fractions({
            "commission_pct": "1e1000000", "slippage_pct": "1",
        }))

    def test_malformed_or_future_evidence_dates_withhold_plan(self):
        for dates in (["!"], [[ "2026-01-09" ]], [True], ["2026-01-11"]):
            with self.subTest(dates=dates):
                plan = self.plan()
                plan["evidence"]["evidence_dates"] = dates
                self.assertNotEqual(self.build(plan)["status"], "plan_ready")

    def test_non_dict_sizing_is_unavailable(self):
        result = self.build(sizing=[])
        self.assertEqual(result["status"], "plan_ready")
        self.assertEqual(result["plan"]["position_sizing"]["status"], "unavailable")

    def test_combined_position_cap_reconciles_base_and_addon(self):
        plan = self.plan(
            add_on_zone={"low": "110", "high": "110"},
            targets=["150", "160", "170"],
        )
        result = self.build(
            plan, sizing={"equity": "10000", "risk_pct": "2",
                          "addon_risk_pct": "2", "max_position_pct": "15"})
        sizing = result["plan"]["position_sizing"]
        base = int(sizing["base_quantity"])
        addon = int(sizing["addon_quantity"])
        total = int(sizing["total_quantity"])
        self.assertEqual(base + addon, total)
        self.assertLessEqual(Decimal(sizing["total_notional_at_worst_entry"]), Decimal("1500"))

    def test_exposure_and_liquidity_caps_reconcile_both_legs(self):
        plan = self.plan(
            add_on_zone={"low": "110", "high": "110"},
            targets=["150", "160", "170"], median_turnover="10000",
        )
        result = self.build(
            plan, sizing={"equity": "10000", "risk_pct": "2",
                          "addon_risk_pct": "2", "max_total_exposure_pct": "5"},
            liquidity_participation_cap_pct=Decimal("5"))
        sizing = result["plan"]["position_sizing"]
        self.assertEqual(int(sizing["base_quantity"]) + int(sizing["addon_quantity"]),
                         int(sizing["total_quantity"]))
        self.assertEqual(Decimal(sizing["total_notional_at_worst_entry"), Decimal("440"))

    def test_configured_liquidity_cap_requires_turnover(self):
        result = self.build(
            sizing={"equity": "10000", "risk_pct": "2"},
            liquidity_participation_cap_pct=Decimal("5"))
        self.assertEqual(result["plan"]["position_sizing"]["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()

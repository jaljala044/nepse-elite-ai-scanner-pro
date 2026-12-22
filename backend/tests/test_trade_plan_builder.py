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
                "evidence_records": [{
                    "record_id": "synthetic-level-source-1",
                    "source_id": "synthetic-chart-source",
                    "schema_version": "1", "record_type": "ohlcv",
                    "available_at": "2026-01-09T10:00:00Z",
                    "session_date": "2026-01-09",
                    "payload_sha256": "a" * 64,
                }],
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
        result = self.build(self.plan(targets=["119.999999999999999999999999999999999999"]))
        self.assertEqual(result["status"], "insufficient_reward_risk")

    def test_extreme_finite_reward_risk_is_serialized_without_infinity(self):
        result = self.build(self.plan(targets=["1e400"]))
        self.assertEqual(result["status"], "plan_ready")
        self.assertEqual(result["plan"]["evidence_attribution_status"], "unverified_geometry_only")
        self.assertIn("evidence_levels_unverified", result["reasons"])
        self.assertNotIn("evidence_levels_attributed", result["reasons"])
        ratio = result["plan"]["gross_reward_risk_first_target_at_worst_entry"]
        self.assertNotIn("inf", ratio.lower())
        self.assertIn("E+", ratio)

    def test_decimal_exponent_overflow_is_rejected_without_exception(self):
        result = self.build(self.plan(targets=["1e1000000"]))
        self.assertNotEqual(result["status"], "plan_ready")

    def test_each_target_provenance_date_is_checked_against_cutoff(self):
        plan = self.plan(targets=[
            {"price": "120", "evidence_date": "2026-01-11"},
            {"price": "130"}, {"price": "140"},
        ])
        result = self.build(plan)
        self.assertNotEqual(result["status"], "plan_ready")
        self.assertIn("targets_evidence_date_after_cutoff", result["reasons"])

    def test_optional_future_level_is_dropped_not_used(self):
        plan = self.plan(support_levels=[
            {"price": "95", "evidence_date": "2026-01-11"},
            {"price": "96", "evidence_date": "2026-01-09"},
        ])
        result = self.build(plan)
        self.assertEqual(result["status"], "plan_ready")
        self.assertEqual(result["plan"]["support_levels"], [Decimal("96")])
        self.assertEqual(result["plan"]["dropped_malformed_optional_levels"]["support_levels"], 1)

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

    def test_missing_as_of_withholds_evidence_bound_plan(self):
        result = build_trade_plan(
            self.plan(), horizon="swing", eligible=True, as_of=None,
        )
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["reasons"], ["decision_cutoff_required"])

    def test_investment_horizon_is_withheld_from_generic_trade_plan_helper(self):
        source_record = self.plan()["evidence"]["evidence_records"][0]
        result = build_trade_plan(
            self.plan(
                fundamental_valuation_evidence={
                    "status": "verified", "metrics": {"pe_ratio": "10"},
                    "evidence_records": [source_record],
                },
                risk_evidence={"status": "verified", "evidence_records": [source_record]},
            ),
            horizon="investment", eligible=True, as_of="2026-01-10T10:00:00Z",
        )
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["reasons"], ["investment_requires_dedicated_review_path"])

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
                          "addon_risk_pct": "0.5", "max_position_pct": "15"})
        sizing = result["plan"]["position_sizing"]
        base = int(sizing["base_quantity"])
        addon = int(sizing["addon_quantity"])
        total = int(sizing["total_quantity"])
        self.assertEqual(base + addon, total)
        self.assertLessEqual(Decimal(sizing["total_notional_at_worst_entry"]), Decimal("1500"))

    def test_explicit_addon_budget_cannot_exceed_remaining_plan_risk(self):
        plan = self.plan(
            add_on_zone={"low": "110", "high": "110"},
            targets=["150", "160", "170"],
        )
        result = self.build(
            plan, sizing={"equity": "10000", "risk_pct": "1",
                          "addon_risk_pct": "5"},
        )
        sizing = result["plan"]["position_sizing"]
        self.assertEqual(sizing["status"], "unavailable",
                         "an add-on reserve larger than the whole-plan budget must fail closed")

    def test_nonzero_addon_reserves_part_of_the_single_plan_risk_budget(self):
        plan = self.plan(
            add_on_zone={"low": "110", "high": "110"},
            targets=["150", "160", "170"],
        )
        result = self.build(
            plan, sizing={"equity": "10000", "risk_pct": "2",
                          "addon_risk_pct": "0.5"},
        )
        sizing = result["plan"]["position_sizing"]
        self.assertEqual(sizing["base_quantity"], "7")
        self.assertEqual(sizing["addon_quantity"], "2")
        self.assertEqual(sizing["total_quantity"], "9")
        self.assertLessEqual(
            Decimal(sizing["total_risk_amount"]),
            Decimal(sizing["risk_budget"]),
        )

    def test_exposure_cap_is_stricter_than_liquidity_cap(self):
        plan = self.plan(
            add_on_zone={"low": "110", "high": "110"},
            targets=["150", "160", "170"], median_turnover="10000",
        )
        result = self.build(
            plan, sizing={"equity": "10000", "risk_pct": "2",
                          "addon_risk_pct": "0.5"},
            max_total_exposure_pct_of_equity=Decimal("2.2"),
            liquidity_participation_cap_pct=Decimal("50"))
        sizing = result["plan"]["position_sizing"]
        self.assertEqual((int(sizing["base_quantity"]),
                          int(sizing["addon_quantity"]),
                          int(sizing["total_quantity"])), (2, 0, 2))
        self.assertEqual(Decimal(sizing["total_notional_at_worst_entry"]), Decimal("220"))
        self.assertIn("position_or_exposure", sizing["capped_by"])
        self.assertNotIn("liquidity_participation", sizing["capped_by"])

    def test_liquidity_cap_is_stricter_than_exposure_cap(self):
        plan = self.plan(
            add_on_zone={"low": "110", "high": "110"},
            targets=["150", "160", "170"], median_turnover="10000",
        )
        result = self.build(
            plan, sizing={"equity": "10000", "risk_pct": "2",
                          "addon_risk_pct": "0.5"},
            max_total_exposure_pct_of_equity=Decimal("50"),
            liquidity_participation_cap_pct=Decimal("5"))
        sizing = result["plan"]["position_sizing"]
        self.assertEqual((int(sizing["base_quantity"]),
                          int(sizing["addon_quantity"]),
                          int(sizing["total_quantity"])), (4, 0, 4))
        self.assertEqual(Decimal(sizing["total_notional_at_worst_entry"]), Decimal("440"))
        self.assertIn("liquidity_participation", sizing["capped_by"])


    def test_negative_keyword_caps_withhold_plan_and_zero_caps_are_valid(self):
        for kwargs in (
            {"max_position_pct_of_equity": Decimal("-1")},
            {"max_total_exposure_pct_of_equity": Decimal("-1")},
            {"liquidity_participation_cap_pct": Decimal("-1")},
        ):
            with self.subTest(kwargs=kwargs):
                result = self.build(
                    sizing={"equity": "10000", "risk_pct": "2",
                            "median_turnover": "10000"},
                    **kwargs)
                self.assertNotEqual(result["status"], "plan_ready")
        for cap_kwargs in (
            {"max_position_pct_of_equity": Decimal("0")},
            {"max_total_exposure_pct_of_equity": Decimal("0")},
            {"liquidity_participation_cap_pct": Decimal("0")},
        ):
            with self.subTest(cap_kwargs=cap_kwargs):
                zero = self.build(
                    plan=self.plan(median_turnover="10000"),
                    sizing={"equity": "10000", "risk_pct": "2",
                            "median_turnover": "10000"},
                    **cap_kwargs,
                )
                self.assertEqual(zero["status"], "plan_ready")
                self.assertEqual(zero["plan"]["position_sizing"]["status"], "computed")
                self.assertEqual(zero["plan"]["position_sizing"]["total_quantity"], "0")

    def test_cost_adjusted_addon_risk_uses_the_same_net_stop_basis(self):
        plan = self.plan(
            add_on_zone={"low": "110", "high": "110"},
            targets=["150", "160", "170"],
        )
        result = self.build(
            plan, cost_model={"commission_pct": "1", "slippage_pct": "0"},
            sizing={"equity": "10000", "risk_pct": "2.19"},
        )
        sizing = result["plan"]["position_sizing"]
        self.assertEqual(sizing["base_quantity"], "9")
        self.assertEqual(sizing["addon_quantity"], "0")
        self.assertEqual(sizing["total_risk_amount"], "198.00")

    def test_configured_liquidity_cap_requires_turnover(self):
        result = self.build(
            sizing={"equity": "10000", "risk_pct": "2"},
            liquidity_participation_cap_pct=Decimal("5"))
        self.assertEqual(result["plan"]["position_sizing"]["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()

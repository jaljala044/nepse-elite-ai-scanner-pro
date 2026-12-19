"""Agent 8 scanner-engine & backtest qualification tests (synthetic only).

Covers: eight-component scoring weights and fail-closed BUY eligibility,
horizon vocabulary consistency, point-in-time look-ahead prevention,
walk-forward ordering, deterministic signal freeze/verify, trade-plan
geometry requirements, core performance metrics and segmented reporting.
All fixtures are synthetic; nothing here is real investment performance.
"""
import unittest

from app.scoring_engine import COMPONENT_WEIGHTS, score_scan, score_feature_bundle
from app.point_in_time import build_as_of_snapshot
from app.signal_tracking import freeze_signal, verify_signal, HORIZONS as SIGNAL_HORIZONS
from app.trade_plan import build_trade_plan, HORIZONS as PLAN_HORIZONS
from app.backtesting_engine import HORIZONS as ENGINE_HORIZONS, authenticate_timestamp, check_lookahead
from app.horizon_outcomes import HORIZONS as OUTCOME_HORIZONS
from app.performance_analytics import evaluate_trades
from app.performance_segmentation import segment_performance, DIMENSIONS
from app.strategy_horizon_policy import HOLDING_BANDS, assess_holding_duration
from app.walk_forward_report import build_walk_forward_report


FULL_COMPONENTS = {
    "wyckoff": 90, "trend": 92, "relative_strength": 88, "broker": 80,
    "volume": 85, "liquidity": 90, "sector": 80, "smc": 90,
}

BUY_GATES = dict(stage1_quality="HIGH", structure_confirmed=True,
                 liquidity_ok=True, market_tradeable=True,
                 reward_risk=2.5, hard_blocks=[])


def _plan(**overrides):
    plan = {
        "entry_zone": {"low": "100", "high": "102"},
        "structural_stop": "95",
        "targets": ["118", "125", "135"],
        "invalidation_conditions": ["close below structural stop"],
        "evidence": {"level_status": "inferred_chart_level",
                     "evidence_dates": ["2026-01-01"]},
    }
    plan.update(overrides)
    return plan


def _trades(n_per_segment=40):
    trades = []
    for i in range(n_per_segment):
        trades.append({
            "symbol": f"S{i % 4}", "side": "BUY", "status": "COMPLETED",
            "net_return_pct": 5.0 if i % 2 == 0 else -2.5,
            "gross_return_pct": 6.0 if i % 2 == 0 else -2.0,
            "exit_reason": "target" if i % 2 == 0 else "stop",
            "horizon": ["t_plus_2", "swing", "positional"][i % 3],
            "sector": ["banking", "hydro", "others"][i % 3],
            "market_regime": "bull" if i % 4 else "bear",
        })
    return trades


class TestComponentWeights(unittest.TestCase):
    def test_weights_match_spec_and_sum_to_100(self):
        self.assertEqual(COMPONENT_WEIGHTS, {
            "wyckoff": 25, "trend": 25, "relative_strength": 15,
            "broker": 10, "volume": 10, "liquidity": 5,
            "sector": 5, "smc": 5,
        })
        self.assertEqual(sum(COMPONENT_WEIGHTS.values()), 100)

    def test_missing_components_never_imputed_as_zero(self):
        partial = {k: v for k, v in FULL_COMPONENTS.items()
                   if k not in ("smc", "sector")}
        out = score_scan(partial, **BUY_GATES)
        self.assertIsNone(out["component_scores"]["smc"])
        self.assertEqual(out["coverage_pct"], 90.0)
        self.assertEqual(out["coverage_status"], "provisional")
        self.assertNotEqual(out["action"], "BUY")
        self.assertTrue(any("coverage" in b for b in out["buy_blockers"]))

    def test_buy_requires_complete_coverage_and_all_gates(self):
        self.assertEqual(score_scan(FULL_COMPONENTS, **BUY_GATES)["action"], "BUY")
        for override in (
            {"stage1_quality": "MEDIUM"}, {"structure_confirmed": False},
            {"liquidity_ok": False}, {"market_tradeable": False},
            {"reward_risk": 1.9}, {"reward_risk": None},
            {"hard_blocks": ["circuit_halt"]},
        ):
            with self.subTest(override=override):
                args = dict(BUY_GATES, **override)
                out = score_scan(FULL_COMPONENTS, **args)
                self.assertNotEqual(out["action"], "BUY")
                self.assertTrue(out["buy_blockers"])

    def test_non_observed_feature_status_not_admitted(self):
        bundle = {name: {"status": "observed", "score": 80}
                  for name in COMPONENT_WEIGHTS}
        bundle["smc"] = {"status": "experimental_only", "score": 99}
        out = score_feature_bundle(bundle, **BUY_GATES)
        self.assertIsNone(out["component_scores"]["smc"])
        self.assertNotEqual(out["action"], "BUY")

    def test_invalid_component_values_rejected(self):
        for bad in (None, -1, 101, float("nan"), float("inf"), True, "x"):
            components = dict(FULL_COMPONENTS, wyckoff=bad)
            with self.subTest(bad=bad):
                if bad is None:
                    continue  # None = legitimately missing, handled above
                with self.assertRaises(ValueError):
                    score_scan(components, **BUY_GATES)


class TestHorizonConsistency(unittest.TestCase):
    def test_horizon_vocabularies_consistent(self):
        expected = {"t_plus_2", "swing", "positional", "investment"}
        self.assertEqual(set(SIGNAL_HORIZONS), expected)
        self.assertEqual(set(PLAN_HORIZONS), expected)
        self.assertEqual(set(OUTCOME_HORIZONS), expected)
        self.assertEqual(set(ENGINE_HORIZONS), expected)

    def test_engine_horizon_session_bands_match_spec(self):
        self.assertEqual(ENGINE_HORIZONS["t_plus_2"], (3, 5))
        self.assertEqual(ENGINE_HORIZONS["swing"], (5, 20))
        self.assertEqual(ENGINE_HORIZONS["positional"], (21, 126))
        self.assertEqual(ENGINE_HORIZONS["investment"], (126, 504))

    def test_holding_policy_protective_exit_never_blocked(self):
        out = assess_holding_duration("swing", "2026-01-01", "2026-01-02",
                                      protective_exit=True)
        self.assertTrue(out["duration_policy_allows_exit"])
        self.assertEqual(out["duration_status"], "below_minimum")


class TestTradePlanGeometry(unittest.TestCase):
    def test_valid_plan_produces_geometry(self):
        out = build_trade_plan(_plan(), horizon="swing", eligible=True,
                               as_of="2026-01-10T00:00:00+00:00")
        self.assertEqual(out["status"], "plan_ready")
        self.assertIsNotNone(out["plan"])

    def test_missing_invalidation_rejected(self):
        plan = _plan()
        del plan["invalidation_conditions"]
        out = build_trade_plan(plan, horizon="swing", eligible=True,
                               as_of="2026-01-10T00:00:00+00:00")
        self.assertEqual(out["status"], "unavailable")
        self.assertIn("missing_invalidation_conditions", out["reasons"])

    def test_bad_structure_and_low_rr_unavailable(self):
        bad_stop = _plan(structural_stop="105")
        out = build_trade_plan(bad_stop, horizon="swing", eligible=True,
                               as_of="2026-01-10T00:00:00+00:00")
        self.assertEqual(out["status"], "unavailable")
        self.assertIn("stop_not_below_entry_zone", out["reasons"])
        tight = _plan(targets=["103", "104", "105"])
        out2 = build_trade_plan(tight, horizon="swing", eligible=True,
                                as_of="2026-01-10T00:00:00+00:00")
        self.assertEqual(out2["status"], "insufficient_reward_risk")

    def test_upstream_eligibility_required(self):
        out = build_trade_plan(_plan(), horizon="swing", eligible=False)
        self.assertEqual(out["status"], "eligibility_unverified")


class TestPointInTimeAndWalkForward(unittest.TestCase):
    def test_as_of_snapshot_excludes_future_records(self):
        records = [
            {"record_id": "a", "available_at": "2026-01-01T00:00:00Z",
             "session_date": "2026-01-01"},
            {"record_id": "b", "available_at": "2026-02-01T00:00:00Z",
             "session_date": "2026-02-01"},
        ]
        snap = build_as_of_snapshot(records, "2026-01-15T00:00:00Z")
        self.assertEqual(len(snap["records"]), 1)
        self.assertEqual(snap["records"][0]["record_id"], "a")

    def test_missing_available_at_never_selected(self):
        records = [{"record_id": "x"}]
        snap = build_as_of_snapshot(records, "2026-01-15T00:00:00Z")
        self.assertEqual(snap["records"], [])

    def test_timestamp_authentication_rejects_naive_and_future(self):
        d, err = authenticate_timestamp("2026-01-01T00:00:00", "ts")
        self.assertIsNone(d)
        self.assertIsNotNone(err)
        _, err = authenticate_timestamp("2026-06-01T00:00:00Z", "ts",
                                        decision_cutoff="2026-01-01T00:00:00Z")
        self.assertIsNotNone(err)

    def test_lookahead_violations_flagged(self):
        violations = check_lookahead(
            signal_decision_time="2026-01-10T00:00:00Z",
            bar_available_at="2026-01-11T00:00:00Z",
            corporate_action_available_at=None,
            fundamentals_available_at=None,
            sector_class_available_at=None,
            require_all=False)
        self.assertTrue(violations)

    def test_walk_forward_train_baseline_never_uses_test(self):
        rows = [{"observation_date": f"2026-01-0{i}",
                 "actual": i % 2, "probability": 0.5 + i * 0.01}
                for i in range(1, 9)]
        report = build_walk_forward_report(rows, min_train_dates=3,
                                           test_dates=2)
        self.assertGreater(report["fold_count"], 0)
        for fold in report["folds"]:
            self.assertLessEqual(fold["test_start"], fold["test_end"])

    def test_signal_freeze_verify_deterministic(self):
        evidence = [{"evidence_id": "e1",
                     "available_at": "2026-01-01T00:00:00Z"}]
        env = freeze_signal(symbol="AAA", decision_time="2026-01-02T00:00:00Z",
                            horizon="swing", action="NO TRADE",
                            methodology="m1", evidence=evidence,
                            details={"k": "v"})
        self.assertTrue(verify_signal(env))
        env2 = freeze_signal(symbol="AAA", decision_time="2026-01-02T00:00:00Z",
                             horizon="swing", action="NO TRADE",
                             methodology="m1", evidence=evidence,
                             details={"k": "v"})
        self.assertEqual(env["signal_id"], env2["signal_id"])
        with self.assertRaises(ValueError):
            freeze_signal(symbol="AAA", decision_time="2026-01-02T00:00:00Z",
                          horizon="swing", action="BUY", methodology="m1",
                          evidence=evidence, details={})


class TestPerformanceMetricsAndSegmentation(unittest.TestCase):
    def test_core_metrics_on_synthetic_trades(self):
        out = evaluate_trades(_trades(40), minimum_sample=10)
        self.assertEqual(out["sample_size"], 40)
        self.assertIsNotNone(out["win_rate_pct"])
        self.assertIsNotNone(out["profit_factor"])
        self.assertIsNotNone(out["expectancy_pct"])
        self.assertIn("buy_accuracy", out)
        self.assertIn("hold_performance", out)
        self.assertIn("exit_hit_rates", out)

    def test_segmentation_by_horizon_sector_regime(self):
        trades = _trades(60)
        report = segment_performance(trades, minimum_sample=5)
        self.assertEqual(report["total_trades"], 60)
        for dim in DIMENSIONS:
            self.assertIn(dim, report["dimensions"])
            segs = report["dimensions"][dim]["segments"]
            self.assertTrue(segs)
            total = sum(s["trade_count"] for s in segs.values())
            self.assertEqual(total, 60)
        horizons = report["dimensions"]["horizon"]["segments"]
        self.assertEqual(set(horizons),
                         {"t_plus_2", "swing", "positional"})

    def test_unclassified_bucket_and_determinism(self):
        trades = [{"net_return_pct": 1.0}, {"net_return_pct": -1.0,
                                            "sector": "banking"}]
        r1 = segment_performance(trades, dimensions=("sector",))
        r2 = segment_performance(trades, dimensions=("sector",))
        self.assertEqual(r1, r2)
        segs = r1["dimensions"]["sector"]["segments"]
        self.assertIn("unclassified", segs)
        self.assertIn("banking", segs)

    def test_segmentation_rejects_unknown_dimension(self):
        with self.assertRaises(ValueError):
            segment_performance([], dimensions=("broker",))

    def test_segment_context_supplies_curve_metrics(self):
        trades = [{"net_return_pct": 2.0, "gross_return_pct": 3.0,
                   "exit_reason": "target", "horizon": "swing"}
                  for _ in range(5)]
        plain = segment_performance(trades, dimensions=("horizon",),
                                    minimum_sample=1)
        self.assertIsNone(
            plain["dimensions"]["horizon"]["segments"]["swing"]
            ["metrics"]["max_drawdown_pct"])
        with_curve = segment_performance(
            trades, dimensions=("horizon",), minimum_sample=1,
            segment_context={"horizon:swing": {
                "equity_curve": [100.0, 101.0, 102.0, 101.5, 103.0, 104.0],
                "periods_per_year": 252}})
        metrics = with_curve["dimensions"]["horizon"]["segments"]["swing"]["metrics"]
        self.assertIsNotNone(metrics["max_drawdown_pct"])
        self.assertIsNotNone(metrics["cagr"])

    def test_unresolved_censored_and_unknown_statuses_are_withheld(self):
        completed = _trades(40)
        baseline = segment_performance(
            completed, dimensions=("horizon",), minimum_sample=1,
            cost_grid_pct=(0.1, 0.2))
        contaminated = completed + [
            {"status": "UNRESOLVED", "horizon": "swing", "side": "BUY",
             "net_return_pct": 900.0, "gross_return_pct": 950.0,
             "exit_reason": "target", "outcome": "win"},
            {"status": "unresolved", "horizon": "swing", "side": "SELL",
             "net_return_pct": -900.0, "gross_return_pct": -950.0,
             "exit_reason": "stop", "outcome": "loss"},
            {"status": "CENSORED", "horizon": "swing", "side": "BUY",
             "net_return_pct": 700.0, "gross_return_pct": 750.0,
             "exit_reason": "target", "outcome": "win"},
            {"status": "PARTIALLY_FILLED", "horizon": "swing", "side": "BUY",
             "net_return_pct": 500.0, "gross_return_pct": 550.0,
             "exit_reason": "target", "outcome": "win"},
            {"horizon": "swing", "side": "BUY",
             "net_return_pct": 400.0, "gross_return_pct": 450.0,
             "exit_reason": "target", "outcome": "win"},
        ]
        actual = segment_performance(
            contaminated, dimensions=("horizon",), minimum_sample=1,
            cost_grid_pct=(0.1, 0.2))
        expected_swing = baseline["dimensions"]["horizon"]["segments"]["swing"]
        actual_swing = actual["dimensions"]["horizon"]["segments"]["swing"]
        self.assertEqual(actual_swing["metrics"], expected_swing["metrics"])
        self.assertEqual(actual_swing["completed_trade_count"],
                         expected_swing["completed_trade_count"])
        self.assertEqual(actual_swing["valid_return_samples"],
                         expected_swing["valid_return_samples"])
        self.assertEqual(actual_swing["unresolved_or_censored"], 3)
        self.assertEqual(actual_swing["withheld_status_count"], 2)
        self.assertEqual(actual_swing["trade_count"],
                         actual_swing["completed_trade_count"] + 5)

    def test_missing_status_is_not_assumed_completed(self):
        report = segment_performance(
            [{"horizon": "swing", "net_return_pct": 12.0,
              "gross_return_pct": 15.0, "exit_reason": "target"}],
            dimensions=("horizon",), minimum_sample=1)
        segment = report["dimensions"]["horizon"]["segments"]["swing"]
        self.assertEqual(segment["trade_count"], 1)
        self.assertEqual(segment["completed_trade_count"], 0)
        self.assertEqual(segment["valid_return_samples"], 0)
        self.assertEqual(segment["withheld_status_count"], 1)
        self.assertIsNone(segment["metrics"]["win_rate_pct"])
        self.assertTrue(segment["metrics"]["insufficient_sample"])

    def test_periodic_ratios_withheld_without_explicit_returns(self):
        trades = [dict(t, horizon="swing") for t in _trades(40)]
        report = segment_performance(
            trades, dimensions=("horizon",), minimum_sample=5,
            segment_context={"horizon:swing": {"periods_per_year": 252}})
        metrics = report["dimensions"]["horizon"]["segments"]["swing"]["metrics"]
        self.assertIsNone(metrics["sharpe"])
        self.assertIsNone(metrics["sortino"])

        # A curve can support drawdown/CAGR, but it does not make irregular
        # trade outcomes periodic return observations.
        curve_report = segment_performance(
            trades, dimensions=("horizon",), minimum_sample=5,
            segment_context={"horizon:swing": {
                "equity_curve": [100, 110, 105, 120],
                "periods_per_year": 252,
                "start_date": "2026-01-01",
                "end_date": "2026-01-04",
            }})
        curve_metrics = curve_report["dimensions"]["horizon"]["segments"]["swing"]["metrics"]
        self.assertIsNotNone(curve_metrics["max_drawdown_pct"])
        self.assertIsNone(curve_metrics["sharpe"])
        self.assertIsNone(curve_metrics["sortino"])

    def test_periodic_ratios_accept_explicit_segment_returns(self):
        trades = [dict(t, horizon="swing") for t in _trades(40)]
        periodic_returns = [0.01 if i % 2 == 0 else -0.005 for i in range(40)]
        report = segment_performance(
            trades, dimensions=("horizon",), minimum_sample=5,
            segment_context={"horizon:swing": {
                "returns": periodic_returns,
                "periods_per_year": 252,
            }})
        metrics = report["dimensions"]["horizon"]["segments"]["swing"]["metrics"]
        self.assertIsNotNone(metrics["sharpe"])
        self.assertIsNotNone(metrics["sortino"])

    def test_strategy_returns_require_matching_strategy_dates(self):
        trades = [dict(t, horizon="swing") for t in _trades(40)]
        with self.assertRaisesRegex(ValueError, "strategy_returns_dates_length_mismatch"):
            segment_performance(
                trades, dimensions=("horizon",), minimum_sample=5,
                segment_context={"horizon:swing": {
                    "returns": [0.01, 0.02, 0.03],
                    "strategy_dates": ["2026-01-01", "2026-01-02"],
                    "periods_per_year": 252,
                }})

    def test_benchmark_returns_require_matching_benchmark_dates(self):
        trades = [dict(t, horizon="swing") for t in _trades(40)]
        with self.assertRaisesRegex(ValueError, "benchmark_returns_dates_length_mismatch"):
            segment_performance(
                trades, dimensions=("horizon",), minimum_sample=5,
                segment_context={"horizon:swing": {
                    "returns": [0.01, 0.02, 0.03],
                    "strategy_dates": ["2026-01-01", "2026-01-02", "2026-01-03"],
                    "benchmark_returns": [0.005, 0.01, 0.015],
                    "benchmark_dates": ["2026-01-02", "2026-01-03"],
                    "periods_per_year": 252,
                }})

    def test_benchmark_alignment_uses_common_dates_across_different_calendars(self):
        trades = [dict(t, horizon="swing") for t in _trades(40)]
        report = segment_performance(
            trades, dimensions=("horizon",), minimum_sample=5,
            segment_context={"horizon:swing": {
                "returns": [0.01, 0.02, 0.03],
                "strategy_dates": ["2026-01-01", "2026-01-02", "2026-01-03"],
                "benchmark_returns": [0.004, 0.006],
                "benchmark_dates": ["2026-01-02", "2026-01-03"],
                "periods_per_year": 252,
            }})
        benchmark = report["dimensions"]["horizon"]["segments"]["swing"]["metrics"]["benchmark_relative"]
        self.assertEqual(benchmark["sample_size"], 2)
        self.assertEqual(benchmark["alignment_basis"], "verified_date_alignment")

    def test_benchmark_is_withheld_without_both_date_arrays(self):
        trades = [dict(t, horizon="swing") for t in _trades(40)]
        periodic_returns = [0.01 if i % 2 == 0 else -0.005 for i in range(40)]
        benchmark_returns = [0.005 if i % 2 == 0 else -0.002 for i in range(40)]
        report = segment_performance(
            trades, dimensions=("horizon",), minimum_sample=5,
            segment_context={"horizon:swing": {
                "returns": periodic_returns,
                "benchmark_returns": benchmark_returns,
                "periods_per_year": 252,
            }})
        benchmark = report["dimensions"]["horizon"]["segments"]["swing"]["metrics"]["benchmark_relative"]
        self.assertEqual(benchmark["sample_size"], 0)
        self.assertIsNone(benchmark["alpha"])
        self.assertIsNone(benchmark["beta"])
    def test_segment_context_validated(self):
        with self.assertRaises(ValueError):
            segment_performance([], segment_context={"badkey": {}})
        with self.assertRaises(ValueError):
            segment_performance([], segment_context={"horizon:x": {"bogus": 1}})

    def test_invalid_benchmark_dates_rejected(self):
        with self.assertRaisesRegex(ValueError, "strategy_dates_contains_invalid_iso_date"):
            segment_performance([], segment_context={"horizon:x": {
                "returns": [0.01, 0.02], "strategy_dates": ["invalid-A", "invalid-B"]}})
        with self.assertRaisesRegex(ValueError, "benchmark_dates_contains_invalid_iso_date"):
            segment_performance([], segment_context={"horizon:x": {
                "returns": [0.01], "strategy_dates": ["2026-01-01"],
                "benchmark_returns": [0.005], "benchmark_dates": ["20260101"]}})

    def test_incomplete_undated_equity_curve_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "incomplete_undated_equity_curve_not_supported"):
            segment_performance([], segment_context={"horizon:x": {
                "equity_curve": [100.0, None, 110.0], "periods_per_year": 1}})

    def test_dated_curve_with_interior_gap_keeps_endpoint_cagr_only(self):
        trades = [dict(t, horizon="swing") for t in _trades(40)]
        report = segment_performance(
            trades, dimensions=("horizon",), minimum_sample=5,
            segment_context={"horizon:swing": {
                "equity_curve": [100.0, None, 110.0],
                "start_date": "2024-01-01",
                "end_date": "2026-01-01",
            }})
        metrics = report["dimensions"]["horizon"]["segments"]["swing"]["metrics"]
        self.assertIsNotNone(metrics["cagr"]["cagr"])
        self.assertIsNone(metrics["max_drawdown_pct"])
        self.assertEqual(metrics["equity_completeness"], "incomplete")

    def test_invalid_undated_curve_observations_are_rejected(self):
        for bad in (float("nan"), float("inf"), "not-a-number"):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(
                        ValueError, "incomplete_undated_equity_curve_not_supported"):
                    segment_performance([], segment_context={"horizon:x": {
                        "equity_curve": [100.0, bad, 110.0],
                        "periods_per_year": 1,
                    }})

    def test_invalid_curve_endpoints_are_rejected_even_when_dated(self):
        for curve in ([None, 105.0, 110.0], [100.0, 105.0, float("nan")]):
            with self.subTest(curve=curve):
                with self.assertRaisesRegex(ValueError, "equity_curve_requires_valid_endpoints"):
                    segment_performance([], segment_context={"horizon:x": {
                        "equity_curve": curve,
                        "start_date": "2024-01-01",
                        "end_date": "2026-01-01",
                    }})

    def test_walk_forward_baseline_uses_training_outcomes_only(self):
        rows = [{"observation_date": f"2026-01-{i:02d}",
                 "actual": i % 2, "probability": 0.5}
                for i in range(1, 11)]
        first = build_walk_forward_report(rows, min_train_dates=3, test_dates=2)["folds"][0]
        self.assertAlmostEqual(first["train_prevalence_baseline"], 2 / 3)
        self.assertAlmostEqual(first["baseline_brier_score"], 5 / 18)
        changed = [dict(row) for row in rows]
        for row in changed[5:]:
            row["actual"] = 1 - row["actual"]
        second = build_walk_forward_report(changed, min_train_dates=3, test_dates=2)["folds"][0]
        self.assertEqual(first["train_prevalence_baseline"], second["train_prevalence_baseline"])
        self.assertEqual(first["baseline_brier_score"], second["baseline_brier_score"])


if __name__ == "__main__":
    unittest.main()

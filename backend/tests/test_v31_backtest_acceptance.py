import unittest
from copy import deepcopy
from decimal import Decimal

from app.backtest_acceptance import digest, rolling_sessions, run_synthetic_suite
from app.performance_analytics import evaluate_portfolio_sessions
from app.risk_gates import evaluate_risk_gates
from app.signal_tracking import verify_signal
from app.trade_plan import build_trade_plan
from test_trade_plan_risk_gates import AS_OF, _plan
import test_trade_plan_risk_gates as gate_fixtures


class IndependentBacktestAcceptance(unittest.TestCase):
    def test_scenarios_are_reproducible_and_no_execution_claims_are_published(self):
        report = run_synthetic_suite()
        self.assertEqual(digest(report), digest(run_synthetic_suite()))
        self.assertFalse(report["certified_backtest"])
        self.assertEqual(report["admitted_records"], 0)
        scenarios = report["synthetic_scenarios"]
        self.assertEqual(len(scenarios), 11)
        for scenario in scenarios.values():
            manifest = scenario["manifest"]
            self.assertEqual(digest(manifest["configuration"]), manifest["configuration_sha256"])
            self.assertEqual(set(scenario["horizons"]), {"t_plus_2", "swing", "positional", "investment"})
            for horizon in scenario["horizons"].values():
                self.assertTrue(verify_signal(horizon["signal"]))
                self.assertFalse(horizon["replay"]["production_enabled"])
                self.assertEqual(horizon["signal"]["record"]["action"], "NO TRADE")
        self.assertEqual(scenarios["bull"]["horizons"]["swing"]["replay"]["metrics"]["sample_size"], 1)
        self.assertEqual(scenarios["liquidity_contraction"]["horizons"]["swing"]["replay"]["trades"][0]["fill_status"], "partial")
        self.assertEqual(scenarios["price_gap"]["horizons"]["swing"]["replay"]["trades"][0]["exit_price"], "80")
        for name in ("missing_observation", "delayed_execution", "false_breakout", "corporate_action_uncertainty"):
            self.assertEqual(scenarios[name]["horizons"]["swing"]["replay"]["metrics"]["sample_size"], 0)

    def test_rolling_windows_exclude_archive(self):
        dates = ["2014-12-31", "2015-01-01", "2021-12-31", "2022-12-01", "2024-12-01", "2026-12-01"]
        self.assertEqual(rolling_sessions(dates, 3), dates[4:])
        self.assertEqual(rolling_sessions(dates, 5), dates[2:])
        self.assertEqual(rolling_sessions(["2014-12-31", "2015-01-01", "2017-12-31"], 5),
                         ["2015-01-01", "2017-12-31"])

    def test_pit_risk_cannot_pass_with_missing_malformed_or_conflicting_availability(self):
        clear = gate_fixtures.RiskGateTests()._clear_evidence()
        for update in ({}, {"available_at": "bad"},
                       {"available_at": "2026-01-09T12:00:00"},
                       {"available_at": "2026-01-09T12:00:00+00:00", "decision_time": "2026-01-10T12:01:00+00:00"}):
            with self.subTest(update=update):
                inputs = deepcopy(clear)
                inputs["liquidity"].pop("available_at")
                inputs["liquidity"].update(update)
                result = evaluate_risk_gates(inputs, horizon="swing", as_of=AS_OF)
                self.assertIn("illiquidity", result["hard_blocks"])

    def test_add_on_respects_combined_risk_and_quantity(self):
        result = build_trade_plan(
            _plan(median_turnover="1000000"), horizon="swing", eligible=True,
            as_of=AS_OF, cost_model={"commission_pct": "0.1", "slippage_pct": "0.2"},
            sizing={"equity": "100000", "risk_pct": "1", "addon_risk_pct": "5",
                    "max_position_pct": "80", "max_total_exposure_pct": "90"},
            liquidity_participation_cap_pct=Decimal("0.2"))
        sizing = result["plan"]["position_sizing"]
        self.assertLessEqual(Decimal(sizing["total_risk_amount"]), Decimal(sizing["risk_budget"]))
        self.assertLessEqual(Decimal(sizing["total_notional_at_worst_entry"]), 2000)
        self.assertEqual(int(sizing["total_quantity"]), int(sizing["base_quantity"]) + int(sizing["addon_quantity"]))
        self.assertEqual(Decimal(sizing["concentration_cap_pct"]), 25)

    def test_portfolio_metrics_use_aligned_daily_samples(self):
        metrics = evaluate_portfolio_sessions([
            {"date": "2026-01-01", "equity": 100, "gross_exposure": 50, "largest_position": 25, "benchmark": 100},
            {"date": "2026-01-02", "equity": 90, "gross_exposure": 45, "largest_position": 20, "benchmark": 98},
            {"date": "2026-01-03", "equity": 105, "gross_exposure": 70, "largest_position": 30, "benchmark": 104},
        ])
        self.assertAlmostEqual(metrics["max_drawdown_pct"], 10)
        self.assertEqual(metrics["longest_drawdown_sessions"], 1)
        self.assertEqual(metrics["longest_losing_streak_sessions"], 1)
        self.assertAlmostEqual(metrics["benchmark_relative_return_pp"], 1)
        self.assertGreater(metrics["maximum_gross_exposure_pct"], 60)
        self.assertEqual(evaluate_portfolio_sessions([{"date": "2026-01-01", "equity": 0}])["status"], "insufficient_equity")
        self.assertIsNone(evaluate_portfolio_sessions([{"date": "2026-01-01", "equity": 100}])["benchmark_relative_return_pp"])

    def test_qa_layers_attach_machine_readable_reports_per_scenario(self):
        report = run_synthetic_suite()
        scenarios = report["synthetic_scenarios"]
        for name, scenario in scenarios.items():
            with self.subTest(scenario=name):
                qa = scenario["qa"]
                self.assertEqual(
                    set(qa), {"dataset_audit", "stress_suite",
                              "signal_evaluation", "horizon_performance",
                              "portfolio_simulation"})
                audit = qa["dataset_audit"]
                self.assertEqual(audit["dataset_label"], name)
                self.assertIn("look_ahead_bias", audit["checks"])
                self.assertIn("train_test_contamination", audit["checks"])
                self.assertEqual(
                    set(qa["portfolio_simulation"]),
                    {"t_plus_2", "swing", "positional", "investment"})
                for horizon, sim in qa["portfolio_simulation"].items():
                    self.assertIn("equity", sim)
                    self.assertIn("horizon", sim)
                self.assertEqual(
                    set(qa["horizon_performance"]["horizons"]),
                    {"T+2", "SWING", "POSITIONAL", "INVESTMENT"})
        # The missing-bar scenario must surface the gap, never hide it.
        missing = scenarios["missing_observation"]["qa"]["dataset_audit"]
        self.assertEqual(
            missing["checks"]["missing_trading_sessions"]["status"], "WARN")
        # Bull scenario emits BUY signals that the evaluator resolves.
        buys = scenarios["bull"]["qa"]["signal_evaluation"]["by_action"]["BUY"]
        self.assertGreater(buys["signals"], 0)
        self.assertGreater(buys["completed"], 0)
        # QA layers carry no production or admission claims.
        self.assertFalse(report["production_eligible"])
        self.assertEqual(report["admitted_records"], 0)
        self.assertEqual(report["status"], "BACKTEST_BLOCKED_DATA")

    def test_portfolio_sim_never_reuses_unsettled_proceeds(self):
        # CW-B17 regression on this baseline: T+2 proceeds must stay
        # locked; a same-symbol re-entry cannot be funded by them.
        from app import portfolio_simulation
        cfg = portfolio_simulation.PortfolioConfig(
            initial_cash=100000.0, settlement_lag_days=2)
        sim = portfolio_simulation.PortfolioSim(config=cfg, cash=cfg.initial_cash)
        # Day 1: spend nearly all cash on AAA.
        self.assertTrue(sim.open_position("AAA", "s", 900, 100.0, "2026-01-05"))
        # Day 2: close at a gain; proceeds are pending settlement.
        self.assertIsNotNone(sim.close_position("AAA", 200.0, "2026-01-06"))
        self.assertEqual(sim.cash, 10000.0)
        # A new position costing more than settled cash must be refused
        # even though pending proceeds would cover it after settlement.
        self.assertFalse(sim.open_position("BBB", "s", 100, 500.0, "2026-01-07"))
        self.assertIn("INSUFFICIENT_CASH",
                      [v["type"] for v in sim.violations])
        # After the lag elapses the proceeds settle into cash.
        for _ in range(cfg.settlement_lag_days + 1):
            sim.step_day()
        self.assertGreater(sim.cash, 10000.0)
        # Unresolved positions keep capital reserved, never released.
        self.assertTrue(sim.open_position("CCC", "s", 10, 100.0, "2026-01-12"))
        sim.mark_unresolved("CCC")
        self.assertEqual(sim.reserved_capital, 1000.0)
        rep = sim.report()
        self.assertIn("reserved_capital_unresolved", rep)

    def test_opening_fill_does_not_use_same_session_end_of_day_volume(self):
        from unittest.mock import patch
        from app import backtest_acceptance

        build_fixture = backtest_acceptance._fixture

        def with_zero_entry_volume(options):
            sessions, cutoff, candidate, bars = build_fixture(options)
            for bar in bars:
                if bar["date"] == sessions[17]:
                    bar["volume"] = 0
            return sessions, cutoff, candidate, bars

        with patch.object(backtest_acceptance, "_fixture", with_zero_entry_volume):
            report = run_synthetic_suite()
        replay = report["synthetic_scenarios"]["bull"]["horizons"]["swing"]["replay"]
        self.assertEqual(replay["trades"][0]["filled_quantity"], "100")

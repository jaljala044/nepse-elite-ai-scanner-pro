"""B06-B10 acceptance tests — deterministic synthetic fixtures only.

Covers: look-ahead, survivorship, corporate-action leakage, delisted/
merged, missing sessions, duplicates, stale prices, OHLCV geometry,
suspension, unverified broker/sector, quarantine, execution assumptions,
post-signal availability, window contamination; per-horizon reports;
portfolio sim; signal eval; robustness stress suite.
"""
import unittest

from app import backtest_qa_bias as qa
from app import horizon_performance as hp
from app import portfolio_simulation as ps
from app import signal_evaluation as se
from app import backtest_robustness as br
from tests.fixtures import backtest_synthetic as fx


def _bars(n_symbols=3, n_days=60, **kw):
    skip = kw.pop("skip", set())
    days = fx.trading_days("2015-01-05", n_days, skip=skip)
    cal = fx.make_calendar("2015-01-05", n_days)
    cal_dates = {c["trade_date"] for c in cal}
    bars = fx.make_bars([f"S{i}" for i in range(n_symbols)], days, **kw)
    qbars = [qa.Bar(b.symbol, b.trade_date, b.open, b.high, b.low, b.close,
                    b.volume, source=b.source) for b in bars]
    return qbars, cal_dates, days


class BiasAuditTests(unittest.TestCase):
    def test_clean_dataset_passes_core_checks(self):
        bars, cal_dates, _ = _bars()
        rep = qa.audit_bars(bars, calendar_dates=cal_dates,
                            execution_assumption="next_open")
        d = rep.to_dict()
        for name in ["duplicate_observations", "invalid_ohlcv_geometry",
                     "quarantined_records", "look_ahead_bias",
                     "survivorship_bias", "corporate_action_leakage",
                     "unrealistic_execution_assumptions"]:
            self.assertEqual(d["checks"][name]["status"], "PASS", name)

    def test_look_ahead_non_open_session_bars_fail(self):
        bars, cal, _ = _bars()
        bars[0].session_state = "VERIFIED_CLOSED"
        rep = qa.audit_bars(bars, calendar_dates=cal)
        self.assertEqual(rep.checks["look_ahead_bias"]["status"], "FAIL")

    def test_duplicate_observations_fail(self):
        bars, cal, _ = _bars(n_days=10)
        bars.append(bars[0])
        rep = qa.audit_bars(bars, calendar_dates=cal)
        self.assertEqual(rep.checks["duplicate_observations"]["status"], "FAIL")

    def test_stale_prices_detected(self):
        days = fx.trading_days("2015-01-05", 10)
        bars = fx.make_bars(["AAA", "BBB"], days, stale_after=days[5],
                            stale_symbol="AAA")
        qbars = [qa.Bar(b.symbol, b.trade_date, b.open, b.high, b.low,
                        b.close, b.volume) for b in bars]
        rep = qa.audit_bars(qbars)
        self.assertEqual(rep.checks["stale_prices"]["status"], "WARN")

    def test_invalid_geometry_detected(self):
        bars, cal, _ = _bars(n_days=5)
        bars[0].open = bars[0].high * 1.5
        rep = qa.audit_bars(bars, calendar_dates=cal)
        self.assertEqual(rep.checks["invalid_ohlcv_geometry"]["status"], "FAIL")

    def test_delisted_symbol_flagged(self):
        # Case A: delisted name WITHIN its verified period is correct —
        # only bars AFTER the delist date are leakage.
        bars, cal, _ = _bars()
        bars[3].listed = False
        bars[3].delist_date = bars[0].trade_date  # delisted earlier
        rep = qa.audit_bars(bars, calendar_dates=cal)
        self.assertEqual(rep.checks["survivorship_bias"]["status"], "FAIL")
        self.assertEqual(
            rep.checks["delisted_or_merged_securities"]["status"], "FAIL")

    def test_delisted_within_period_passes(self):
        bars, cal, _ = _bars(n_days=5)
        bars[0].listed = False
        bars[0].delist_date = bars[-1].trade_date  # all bars before delist
        rep = qa.audit_bars(bars, calendar_dates=cal)
        self.assertEqual(rep.checks["survivorship_bias"]["status"], "PASS")

    def test_corporate_action_leakage(self):
        bars, cal, _ = _bars(n_days=5)
        bars[2].corporate_action_after = bars[0].trade_date
        rep = qa.audit_bars(bars, calendar_dates=cal)
        self.assertEqual(rep.checks["corporate_action_leakage"]["status"],
                         "FAIL")

    def test_quarantined_records_flagged(self):
        bars, cal, _ = _bars(n_days=5)
        bars[0].quarantined = True
        rep = qa.audit_bars(bars, calendar_dates=cal)
        self.assertEqual(rep.checks["quarantined_records"]["status"], "FAIL")

    def test_suspended_and_unverified_flagged(self):
        bars, cal, _ = _bars(n_days=5)
        bars[0].suspended = True
        bars[1].sector_verified = False
        rep = qa.audit_bars(bars, calendar_dates=cal)
        self.assertEqual(rep.checks["suspended_securities"]["status"], "WARN")
        self.assertEqual(rep.checks["unverified_broker_sector"]["status"],
                         "WARN")

    def test_unrealistic_execution_rejected(self):
        bars, cal, _ = _bars(n_days=5)
        rep = qa.audit_bars(bars, calendar_dates=cal,
                            execution_assumption="same_bar_signal_price")
        self.assertEqual(
            rep.checks["unrealistic_execution_assumptions"]["status"], "FAIL")

    def test_post_signal_availability(self):
        bars, cal, _ = _bars(n_days=5)
        rep = qa.audit_bars(bars, calendar_dates=cal, signals=[
            {"symbol": "S0", "signal_date": bars[0].trade_date,
             "earliest_usable_date": bars[1].trade_date},
            {"symbol": "S0", "signal_date": bars[1].trade_date,
             "earliest_usable_date": bars[1].trade_date},
        ])
        self.assertEqual(
            rep.checks["data_availability_after_signal"]["status"], "FAIL")

    def test_train_test_contamination(self):
        rep = qa.audit_bars([], train_window=("2015-01-01", "2016-01-01"),
                            test_window=("2015-12-01", "2017-01-01"))
        self.assertEqual(rep.checks["train_test_contamination"]["status"],
                         "FAIL")
        rep2 = qa.audit_bars([], train_window=("2015-01-01", "2015-06-01"),
                             test_window=("2015-07-01", "2016-01-01"))
        self.assertEqual(rep2.checks["train_test_contamination"]["status"],
                         "PASS")

    def test_missing_sessions_warn(self):
        all_days = fx.trading_days("2015-01-05", 20)
        skip = {all_days[3]}
        bars, cal, _ = _bars(n_days=20, skip=skip)
        rep = qa.audit_bars(bars, calendar_dates=cal)
        self.assertEqual(rep.checks["missing_trading_sessions"]["status"],
                         "WARN")


class _Approx:
    def __init__(self, x):
        self.x = x

    def __eq__(self, o):
        return abs(o - self.x) < 1e-6


def approx(x):
    return _Approx(x)


def _trade(horizon, net, status="COMPLETED", costs=10.0):
    return hp.Trade("S0", "2015-01-05", "2015-01-20", 100.0,
                    100.0 + net, 10.0, horizon, status=status, costs=costs)


class HorizonPerformanceTests(unittest.TestCase):
    def test_metrics_and_unresolved_excluded(self):
        trades = ([_trade("T+2", 50), _trade("T+2", -30), _trade("T+2", 20)] +
                  [_trade("SWING", 100)] +
                  [_trade("POSITIONAL", -10, status="UNRESOLVED")])
        rep = hp.full_report(trades)
        t2 = rep["horizons"]["T+2"]
        self.assertEqual(t2["completed_trades"], 3)
        self.assertAlmostEqual(t2["win_rate"], 2 / 3)
        pos = rep["horizons"]["POSITIONAL"]
        self.assertEqual(pos["completed_trades"], 0)
        self.assertEqual(pos["unresolved_trades"], 1)
        self.assertIsNone(pos["win_rate"])
        self.assertTrue(rep["synthetic"])

    def test_small_sample_flag(self):
        rep = hp.horizon_report([_trade("INVESTMENT", 5)], "INVESTMENT")
        self.assertEqual(rep["confidence"], "INSUFFICIENT_SAMPLE")
        self.assertTrue(rep["small_sample_warning"])

    def test_profit_factor_and_expectancy(self):
        trades = [_trade("SWING", 100, costs=0), _trade("SWING", -50, costs=0)]
        rep = hp.horizon_report(trades, "SWING")
        self.assertAlmostEqual(rep["profit_factor"], 2.0)
        self.assertAlmostEqual(rep["expectancy"], 250.0)

    def test_case_g_breakeven_separate(self):
        # +10/-5/0/missing -> wins 1, losses 1, breakeven 1, win rate
        # over valid returns only.
        trades = []
        for i, (net, st) in enumerate([(10, "COMPLETED"), (-5, "COMPLETED"),
                                       (0, "COMPLETED"),
                                       (None, "UNRESOLVED")]):
            t = _trade("T+2", net if net is not None else 0, costs=0)
            t.status = st
            if net is None:
                t.exit_price = None
            trades.append(t)
        rep = hp.horizon_report(trades, "T+2")
        self.assertEqual(rep["wins"], 1)
        self.assertEqual(rep["losses"], 1)
        self.assertEqual(rep["breakeven"], 1)
        self.assertAlmostEqual(rep["win_rate"], 1 / 3, places=4)

    def test_case_h_equity_drawdown(self):
        rep = hp.horizon_report(
            [_trade("SWING", 10)], "SWING",
            equity_curve=[100000, 120000, 90000, 110000])
        self.assertAlmostEqual(rep["max_drawdown"], 0.25)
        self.assertEqual(rep["max_drawdown_basis"], "portfolio_equity")

    def test_out_of_window_trades_flagged(self):
        t = _trade("T+2", 10)
        t.sessions_held = 60  # outside 3-5 window
        rep = hp.horizon_report([t], "T+2")
        self.assertEqual(rep["out_of_window_trades"], ["S0"])

    def test_horizons_never_aggregated(self):
        rep = hp.full_report([_trade("T+2", 10), _trade("INVESTMENT", -5)])
        self.assertEqual(set(rep["horizons"]),
                         {"T+2", "SWING", "POSITIONAL", "INVESTMENT"})
        self.assertNotIn("combined", rep)


def _sim(**kw):
    cfg = ps.PortfolioConfig(**kw)
    return ps.PortfolioSim(cfg, cfg.initial_cash)


class PortfolioSimulationTests(unittest.TestCase):
    def test_capital_allocation_and_cash(self):
        sim = _sim()
        self.assertTrue(sim.open_position("AAA", "BANK", 100, 100.0,
                                          "2015-01-05"))
        self.assertEqual(sim.cash, 990_000)
        self.assertTrue(sim.open_position("BBB", "INS", 100, 100.0,
                                          "2015-01-05"))
        self.assertEqual(sim.report()["equity"], 1_000_000)

    def test_insufficient_cash_rejected(self):
        sim = _sim(initial_cash=1_000)
        self.assertFalse(sim.open_position("AAA", "BANK", 100, 100.0,
                                           "2015-01-05"))
        self.assertTrue(any(v["type"] == "INSUFFICIENT_CASH"
                            for v in sim.violations))

    def test_sector_concentration_rejected_pre_trade(self):
        # Case D: breach must reject BEFORE execution, not log after.
        sim = _sim(initial_cash=100_000, max_sector_pct=0.5,
                   max_position_pct=0.4, max_gross_exposure_pct=1.0)
        self.assertTrue(sim.open_position("A", "BANK", 400, 100.0,
                                          "2015-01-05"))
        self.assertFalse(sim.open_position("B", "BANK", 400, 100.0,
                                           "2015-01-05"))
        self.assertTrue(any(v["type"] == "MAX_SECTOR_PCT_REJECTED"
                            and v.get("pre_trade") for v in sim.violations))
        self.assertNotIn("B", sim.positions)

    def test_security_concentration_rejected_pre_trade(self):
        sim = _sim(initial_cash=100_000, max_position_pct=0.05,
                   max_sector_pct=1.0, max_gross_exposure_pct=1.0)
        self.assertFalse(sim.open_position("AAA", "BANK", 600, 100.0,
                                           "2015-01-05"))
        self.assertTrue(any(v["type"] == "MAX_POSITION_PCT_REJECTED"
                            for v in sim.violations))
        self.assertNotIn("AAA", sim.positions)

    def test_concurrent_position_limit(self):
        sim = _sim(initial_cash=100_000, max_concurrent_positions=2,
                   max_position_pct=0.1, max_sector_pct=1.0,
                   max_gross_exposure_pct=1.0)
        results = [sim.open_position(s, "X", 100, 100.0, "2015-01-05")
                   for s in ["A", "B", "C"]]
        self.assertEqual(results, [True, True, False])
        self.assertTrue(any(v["type"] == "MAX_CONCURRENT_POSITIONS_REJECTED"
                            for v in sim.violations))

    def test_settlement_lag_blocks_reuse(self):
        sim = _sim(initial_cash=1_000, settlement_lag_days=2,
                   max_position_pct=1.1, max_sector_pct=1.1,
                   max_gross_exposure_pct=1.1)
        sim.open_position("AAA", "BANK", 10, 100.0, "2015-01-05")
        sim.close_position("AAA", 110.0, "2015-01-06")
        self.assertEqual(sim.cash, 0.0)
        sim.step_day()
        sim.step_day()
        self.assertEqual(sim.cash, approx(1100.0))

    def test_unresolved_position_reserves_capital(self):
        sim = _sim(initial_cash=10_000, max_position_pct=0.6,
                   max_sector_pct=1.0, max_gross_exposure_pct=1.0)
        sim.open_position("AAA", "BANK", 50, 100.0, "2015-01-05")
        sim.mark_unresolved("AAA")
        rep = sim.report()
        self.assertEqual(rep["reserved_capital_unresolved"], 5000.0)
        self.assertEqual(rep["unresolved_positions"], 1)
        sim.step_day()
        self.assertEqual(sim.report()["reserved_capital_unresolved"],
                         5000.0)

    def test_case_c_exact_accounting(self):
        # 100k cash; buy 100@500 -> cash 50k equity 100k;
        # sell@550 -> cash 50k unsettled 55k qty 0 equity 105k;
        # after settlement cash 105k unsettled 0 equity 105k.
        sim = _sim(initial_cash=100_000, settlement_lag_days=2,
                   max_position_pct=0.5, max_sector_pct=1.0,
                   max_gross_exposure_pct=1.0)
        self.assertTrue(sim.open_position("X", "EQ", 100, 500.0,
                                          "2024-01-10"))
        rep = sim.report()
        self.assertEqual(rep["cash"], 50_000)
        self.assertEqual(rep["equity"], approx(100_000))
        sim.close_position("X", 550.0, "2024-01-12")
        rep = sim.report()
        self.assertEqual(rep["cash"], 50_000)
        self.assertEqual(rep["pending_settlement"], approx(55_000))
        self.assertEqual(rep["equity"], approx(105_000))
        self.assertEqual(rep["open_positions"], 0)
        self.assertEqual([p.status for p in sim.positions.values()],
                         ["CLOSED"])
        sim.step_day(); sim.step_day()
        rep = sim.report()
        self.assertEqual(rep["cash"], approx(105_000))
        self.assertEqual(rep["pending_settlement"], 0)
        self.assertEqual(rep["equity"], approx(105_000))

    def test_mark_to_market_drawdown_vs_closed(self):
        sim = _sim(initial_cash=10_000, max_drawdown_pct=0.2,
                   max_position_pct=0.5, max_sector_pct=1.0,
                   max_gross_exposure_pct=1.0)
        sim.open_position("AAA", "BANK", 50, 100.0, "2015-01-05")
        sim.mark_to_market({"AAA": 50.0})
        self.assertEqual(sim.portfolio_drawdown, approx(0.25))
        self.assertTrue(any(v["type"] == "MAX_DRAWDOWN"
                            for v in sim.violations))

    def test_capital_exhaustion_and_loss_streak(self):
        sim = _sim(initial_cash=5_000, max_consecutive_losses=2,
                   max_position_pct=0.5, max_sector_pct=1.0,
                   max_gross_exposure_pct=1.0)
        sim.open_position("AAA", "B", 10, 100.0, "2015-01-05")
        sim.close_position("AAA", 90.0, "2015-01-06")
        sim.open_position("BBB", "B", 10, 100.0, "2015-01-07")
        sim.close_position("BBB", 90.0, "2015-01-08")
        sim.mark_to_market({})
        self.assertEqual(sim.consecutive_losses, 2)
        self.assertTrue(any(v["type"] == "MAX_CONSECUTIVE_LOSSES"
                            for v in sim.violations))

    def test_liquidity_constraint(self):
        sim = _sim(min_avg_daily_value=1000.0)
        self.assertFalse(sim.open_position("ILLIQ", "B", 100, 100.0,
                                           "2015-01-05",
                                           avg_daily_value=100.0))
        self.assertTrue(any(v["type"] == "LIQUIDITY_LIMIT"
                            for v in sim.violations))


def _sig(action="BUY", **kw):
    return se.Signal("S0", action, "2015-01-05T10:00:00",
                     methodology_version="mv1", **kw)


def _bar_series(prices):
    days = fx.trading_days("2015-01-05", len(prices))
    return [{"symbol": "S0", "trade_date": d, "open": p, "high": p * 1.02,
             "low": p * 0.98, "close": p, "volume": 1000}
            for d, p in zip(days, prices)]


class SignalEvaluationTests(unittest.TestCase):
    def test_buy_target_hit_verified_through_level(self):
        bars = _bar_series([100, 100, 100, 120, 120])
        out = se.evaluate_signal(_sig(target_price=110.0, stop_price=90.0),
                                 bars)
        self.assertEqual(out.status, "COMPLETED")
        self.assertEqual(out.exit_reason, "TARGET")

    def test_buy_stop_hit(self):
        bars = _bar_series([100, 100, 80, 120])
        out = se.evaluate_signal(_sig(target_price=130.0, stop_price=90.0),
                                 bars)
        self.assertEqual(out.status, "COMPLETED")
        self.assertEqual(out.exit_reason, "STOP")

    def test_unresolved_not_counted_as_loss(self):
        bars = _bar_series([100, 101, 102])
        out = se.evaluate_signal(_sig(target_price=200.0, stop_price=50.0),
                                 bars)
        self.assertEqual(out.status, "UNRESOLVED")

    def test_censored_no_followup(self):
        out = se.evaluate_signal(_sig(), [])
        self.assertEqual(out.status, "CENSORED")

    def test_same_bar_execution_impossible(self):
        bars = _bar_series([50, 200, 200])
        out = se.evaluate_signal(_sig(target_price=150.0, stop_price=40.0),
                                 bars)
        self.assertEqual(out.entry_price, 200.0)

    def test_signal_preserves_timestamp_and_version(self):
        rep = se.signal_report([_sig("HOLD"), _sig("WAIT")],
                               _bar_series([100] * 5))
        self.assertEqual(rep["methodology_versions"], ["mv1"])
        self.assertEqual(rep["by_action"]["HOLD"]["signals"], 1)
        self.assertTrue(rep["synthetic"])

    def test_missing_structural_levels_restricted(self):
        # Case F: no invented stop/target — restricted execution.
        bars = _bar_series([100, 101, 102, 103])
        out = se.evaluate_signal(_sig(), bars)  # no stop/target
        self.assertEqual(out.status, "UNRESOLVED")
        self.assertEqual(out.exit_reason, "MISSING_STRUCTURAL_LEVELS")

    def test_entry_zone_accuracy(self):
        bars = _bar_series([100, 105, 110])
        out = se.evaluate_signal(
            _sig(entry_zone_low=95.0, entry_zone_high=105.0,
                 target_price=200.0, stop_price=50.0), bars)
        self.assertTrue(out.entry_zone_hit)


class RobustnessTests(unittest.TestCase):
    def _synthetic_bars(self, n=120):
        days = fx.trading_days("2015-01-05", n)
        return [{"symbol": "S0", "trade_date": d, "open": 100 + i,
                 "high": 102 + i, "low": 98 + i, "close": 101 + i,
                 "volume": 5000} for i, d in enumerate(days)]

    def test_stress_suite_flags_and_bootstrap(self):
        bars = self._synthetic_bars()
        rep = br.run_stress_suite(
            bars, scenarios=["baseline", "market_correction", "small_sample",
                             "bootstrap_uncertainty"])
        self.assertTrue(rep["synthetic"])
        self.assertEqual(rep["baseline"]["n"], 119)
        self.assertIn("market_correction", rep["scenarios"])
        self.assertIsNotNone(rep["baseline"]["bootstrap"]["ci_low"])
        self.assertIsInstance(rep["unstable_scenarios"], list)
        self.assertIsInstance(rep["small_sample_scenarios"], list)

    def test_bootstrap_deterministic(self):
        rets = [0.01, -0.02, 0.03] * 20
        self.assertEqual(br.bootstrap_ci(rets, seed=5),
                         br.bootstrap_ci(rets, seed=5))

    def test_stress_scenarios_cover_spec(self):
        for sc in ["higher_transaction_costs", "adverse_slippage",
                   "reduced_liquidity", "delayed_entries", "delayed_exits",
                   "market_correction", "sideways_market",
                   "distribution_regime", "consecutive_losses",
                   "parameter_sensitivity", "out_of_sample", "walk_forward"]:
            self.assertIn(sc, br.SCENARIOS)

    def test_case_i_stress_reaches_simulator(self):
        bars = self._synthetic_bars(60)
        rep = br.run_stress_suite(
            bars, scenarios=["baseline", "higher_transaction_costs",
                             "adverse_slippage", "delayed_entries"])
        for sc in ("higher_transaction_costs", "adverse_slippage",
                   "delayed_entries"):
            self.assertEqual(rep["scenarios"][sc]["status"], "TESTED")
            self.assertNotEqual(
                rep["scenarios"][sc]["mean_return"],
                rep["baseline"]["mean_return"])
        self.assertEqual(rep["ineffective_scenarios"], [])

    def test_case_j_walk_forward_partitions(self):
        days = fx.trading_days("2015-01-05", 120)
        bars_by_symbol = {"S0": [{"symbol": "S0", "trade_date": d,
                                  "open": 100, "high": 101, "low": 99,
                                  "close": 100, "volume": 1000}
                                 for d in days]}
        signals = [{"decision_date": d, "symbol": "S0"}
                   for d in days[::10]]
        rep = br.walk_forward_eval(bars_by_symbol, signals,
                                   train_frac=0.6, val_frac=0.2,
                                   embargo_sessions=5,
                                   horizon_sessions=5,
                                   parameters={"stop_pct": 0.08})
        self.assertEqual(rep["status"], "PARTITIONED")
        r = rep["date_ranges"]
        self.assertLess(r["train"][1], r["validation"][0])
        self.assertLess(r["validation"][1], r["out_of_sample"][0])
        self.assertEqual(rep["parameters_frozen_before_oos"],
                         {"stop_pct": 0.08})
        self.assertTrue(rep["synthetic"])


if __name__ == "__main__":
    unittest.main()

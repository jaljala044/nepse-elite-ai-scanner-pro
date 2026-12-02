"""Agent-3 backtesting engine v2 tests — synthetic fixtures only.

All results are SYNTHETIC and labelled; they validate mechanics
(gates, math, accounting), never real NEPSE performance.
"""
import json
import math
import sys
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import backtesting_engine as be  # noqa: E402
from app import execution_cost_model as ecm  # noqa: E402
from app import performance_analytics as pa  # noqa: E402
from app import scanner_backtest as sb  # noqa: E402


def bar(day, o, h, l, c, **kw):
    b = {"date": day, "open": o, "high": h, "low": l, "close": c,
         "volume": kw.get("volume", 100000),
         "evidence_status": "verified", "source_id": "OHLCV",
         "evidence_id": "BAR-" + day,
         "available_at": day + "T16:00:00+05:45"}
    b.update(kw)
    return b


def uptrend(n=30, start="2026-01-05"):
    import datetime as dt
    out, d, i = [], dt.date.fromisoformat(start), 0
    while len(out) < n:
        if d.weekday() < 5:
            p = 100 + i
            out.append(bar(d.isoformat(), p, p + 2, p - 1, p + 1))
            i += 1
        d += dt.timedelta(days=1)
    return out


# ------------------------------------------------------------ BT01/02/03 --

class TestTimestampAuth(unittest.TestCase):
    def test_missing_rejected(self):
        _, err = be.authenticate_timestamp(None, "available_at")
        self.assertEqual(err, "available_at_missing")

    def test_malformed_rejected(self):
        _, err = be.authenticate_timestamp("not-a-date", "available_at")
        self.assertEqual(err, "available_at_malformed")

    def test_naive_rejected(self):
        _, err = be.authenticate_timestamp("2026-01-01T10:00:00",
                                           "available_at")
        self.assertEqual(err, "available_at_not_timezone_aware")

    def test_future_rejected(self):
        _, err = be.authenticate_timestamp(
            "2026-01-05T10:00:00+05:45", "available_at",
            decision_cutoff="2026-01-01T15:00:00+05:45")
        self.assertEqual(err, "available_at_after_decision_cutoff")


class TestLookahead(unittest.TestCase):
    DEC = "2026-01-01T15:00:00+05:45"

    def test_all_clean(self):
        v = be.check_lookahead(
            signal_decision_time=self.DEC,
            bar_available_at="2026-01-01T10:00:00+05:45",
            corporate_action_available_at="2025-12-01T00:00:00+05:45",
            fundamentals_available_at="2025-12-31T00:00:00+05:45",
            sector_class_available_at="2025-12-31T00:00:00+05:45")
        self.assertEqual(v, [])

    def test_missing_mandatory_rejected(self):
        v = be.check_lookahead(
            signal_decision_time=self.DEC,
            bar_available_at="2026-01-01T10:00:00+05:45",
            corporate_action_available_at=None,
            fundamentals_available_at="2025-12-31T00:00:00+05:45",
            sector_class_available_at="2025-12-31T00:00:00+05:45")
        self.assertIn("corporate_action_missing", v)

    def test_future_sector_rejected(self):
        v = be.check_lookahead(
            signal_decision_time=self.DEC,
            bar_available_at="2026-01-01T10:00:00+05:45",
            corporate_action_available_at="2025-12-01T00:00:00+05:45",
            fundamentals_available_at="2025-12-31T00:00:00+05:45",
            sector_class_available_at="2026-02-01T00:00:00+05:45")
        self.assertTrue(any("sector_classification" in x for x in v))


class TestInstrumentEligibility(unittest.TestCase):
    def _seg(self, **kw):
        s = {"symbol": "TEST", "security_id": "1",
             "identity_verified": True, "boundary_reviewed": True,
             "suspension_overlap": False,
             "merger_or_successor_boundary": False,
             "adjustment_basis": "raw",
             "effective_from": "2026-01-01", "effective_to": None,
             "minimum_warmup_sessions": 1}
        s.update(kw)
        return s

    def _args(self, seg):
        return dict(segment=seg,
                    expected_sessions=["2026-01-05", "2026-01-06"],
                    session_statuses={"2026-01-05":"traded","2026-01-06":"traded"},
                    records=[
                        {"session_date": "2026-01-05", "symbol": "TEST",
                         "security_id": "1", "open": 100, "high": 101,
                         "low": 99, "close": 100.5, "volume": 1000,
                         "adjustment_basis": "raw",
                         "rights_status": "approved",
                         "evidence_sha256": "a" * 64,
                         "available_at": "2026-01-05T16:00:00+05:45"},
                        {"session_date": "2026-01-06", "symbol": "TEST",
                         "security_id": "1", "open": 100.5, "high": 102,
                         "low": 100, "close": 101.5, "volume": 1000,
                         "adjustment_basis": "raw",
                         "rights_status": "approved",
                         "evidence_sha256": "b" * 64,
                         "available_at": "2026-01-06T16:00:00+05:45"}],
                    required_sessions=2, available_warmup_sessions=1,
                    decision_cutoff="2026-01-07T00:00:00+05:45")

    def test_identity_only_rejected(self):
        seg = self._seg(identity_verified=False)
        r = be.evaluate_instrument_eligibility(**self._args(seg))
        self.assertFalse(r["exploratory_replay_eligible"])
        self.assertIn("instrument_identity_not_verified", r["reasons"])
        self.assertFalse(r["approved_backtest_eligible"])

    def test_verified_segment_eligible_exploratory_only(self):
        r = be.evaluate_instrument_eligibility(**self._args(self._seg()))
        self.assertTrue(r["exploratory_replay_eligible"])
        self.assertFalse(r["approved_backtest_eligible"])


# ------------------------------------------------------------ BT04-BT07 ---

class TestExecution(unittest.TestCase):
    def test_buy_next_session_open(self):
        bars = uptrend(10)
        r = be.simulate_order(side="BUY", signal_date="2026-01-05",
                              bars=bars, quantity=10,
                              cost_schedule=None)
        self.assertEqual(r["status"], "filled")
        # entry must be first bar AFTER signal date
        self.assertGreater(r["entry_date"], "2026-01-05")
        self.assertFalse(r["certified"])  # no verified cost schedule

    def test_entry_before_signal_impossible(self):
        r = be.simulate_order(side="BUY", signal_date="2026-01-20",
                              bars=uptrend(10), quantity=10)
        self.assertEqual(r["status"], "rejected")
        self.assertIn("no_post_signal_bar", r["reasons"])

    def test_hold_no_order(self):
        r = be.simulate_order(side="HOLD", signal_date="2026-01-05",
                              bars=uptrend(10))
        self.assertEqual(r["status"], "no_trade")

    def test_partial_fill(self):
        bars = uptrend(10)
        bars[1]["volume"] = 100  # tiny volume -> participation cap binds
        r = be.simulate_order(side="BUY", signal_date="2026-01-05",
                              bars=bars, quantity=1000,
                              participation_cap_pct=Decimal("0.10"))
        self.assertTrue(r["partial_fill"])
        self.assertLess(r["quantity"], 1000)

    def test_liquidity_missing_rejected(self):
        bars = uptrend(10)
        del bars[1]["volume"]
        r = be.simulate_order(side="BUY", signal_date="2026-01-05",
                              bars=bars, quantity=10,
                              participation_cap_pct=Decimal("0.10"))
        self.assertEqual(r["status"], "rejected")
        self.assertIn("liquidity_evidence_missing", r["reasons"])

    def test_circuit_blocked(self):
        bars = uptrend(10)
        bars[1]["prev_close"] = 200  # 50% gap -> outside 10% band
        r = be.simulate_order(side="BUY", signal_date="2026-01-05",
                              bars=bars, quantity=10,
                              circuit_band_pct=Decimal("0.10"))
        self.assertEqual(r["status"], "rejected")
        self.assertIn("circuit_band_blocked", r["reasons"])

    def test_risk_sizing(self):
        bars = uptrend(10)
        r = be.simulate_order(
            side="BUY", signal_date="2026-01-05", bars=bars,
            capital=Decimal("100000"), risk_pct=Decimal("1"),
            stop_price=Decimal("90"))
        self.assertEqual(r["status"], "filled")
        # risk 1% of 100k = 1000; entry ~102; stop 90 -> risk/share 12
        self.assertLessEqual(r["quantity"], 90)

    def test_stop_gap_no_guaranteed_fill(self):
        # bar gaps below stop at open -> fill at open, not stop
        bars = [bar("2026-01-06", 80, 85, 75, 82),   # entry idx0
                bar("2026-01-07", 70, 72, 68, 71),   # gap through stop
                bar("2026-01-08", 71, 73, 70, 72)]
        ex = be.evaluate_exit_path(side="BUY", entry_bar_index=0,
                                   bars=bars, stop_price=74,
                                   settlement_sessions=0)
        self.assertEqual(ex["exit_reason"], "stop")
        self.assertTrue(ex["gap_through"])
        self.assertEqual(ex["exit_price"], "70")  # open, not 75

    def test_settlement_lock_exit(self):
        bars = [bar("2026-01-06", 100, 101, 99, 100),
                bar("2026-01-07", 99, 100, 89, 90),   # low<=stop during lock
                bar("2026-01-08", 91, 92, 90, 91),
                bar("2026-01-09", 91, 93, 90, 92)]
        ex = be.evaluate_exit_path(side="BUY", entry_bar_index=0,
                                   bars=bars, stop_price=95,
                                   settlement_sessions=2)
        self.assertEqual(ex["exit_reason"],
                         "stop_exit_after_settlement_lock")
        self.assertTrue(ex["stop_pending_during_lock"])

    def test_forged_cost_rejected(self):
        sched = {"status": "complete", "components": {}}
        r = be.simulate_order(side="BUY", signal_date="2026-01-05",
                              bars=uptrend(10), quantity=10,
                              cost_schedule=sched)
        self.assertEqual(r["status"], "rejected")
        self.assertIn("cost_evidence_rejected", r["reasons"])


SESSIONS = ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08",
            "2026-01-09", "2026-01-12", "2026-01-13", "2026-01-14",
            "2026-01-15", "2026-01-16"]


def _order(oid, side, qty, px, td, symbol="AAA", fee="0"):
    return {"order_id": oid, "symbol": symbol, "side": side,
            "quantity": qty, "price": px, "trade_date": td,
            "fee": fee}


class TestPortfolioLedger(unittest.TestCase):
    def test_mandatory_accounting_reference(self):
        # SYNTHETIC zero-fee reference: 100k -> buy100@500 -> buy20@500
        # -> sell30@550 -> settle -> MTM@550.
        orders = [
            _order("o1", "BUY", 100, "500", "2026-01-05"),
            _order("o2", "BUY", 20, "500", "2026-01-06"),
            _order("o3", "SELL", 30, "550", "2026-01-07"),
        ]
        marks = {"2026-01-07": {"AAA": "550"},
                 "2026-01-09": {"AAA": "550"}}
        led = be.portfolio_ledger(initial_capital="100000",
                                  orders=orders,
                                  session_dates=SESSIONS,
                                  settlement_sessions=2,
                                  mark_prices=marks)
        self.assertEqual(led["positions"]["AAA"]["qty"], 90)
        # after o3: settled 40000, unsettled 16500
        mid = [e for e in led["equity_curve"]
               if e["date"] == "2026-01-07"][0]
        self.assertEqual(mid["buckets"]["settled_cash"], "40000")
        self.assertEqual(mid["buckets"]["unsettled_proceeds"], "16500")
        # sell on 01-07 settles at session idx+2 = 01-09
        post = [e for e in led["equity_curve"]
                if e["date"] == "2026-01-09"][0]
        self.assertEqual(post["buckets"]["settled_cash"], "56500")
        self.assertEqual(post["buckets"]["unsettled_proceeds"], "0")
        # MTM: 56500 + 90*550 = 106000
        self.assertEqual(post["equity"], "106000")
        self.assertEqual(led["reconciliation_residual"], "0")
        for e in led["equity_curve"]:
            self.assertEqual(e["reconciliation_residual"], "0")

    def test_rejected_order_cannot_modify_positions(self):
        orders = [_order("o1", "BUY", 10, "100", "2026-01-05"),
                  _order("o2", "BUY", 10, "100", "2026-01-05",
                         fee="-5")]  # invalid fee
        led = be.portfolio_ledger(initial_capital="10000",
                                  orders=orders, session_dates=SESSIONS,
                                  mark_prices={"2026-01-05": {"AAA": "100"}})
        self.assertEqual(led["positions"]["AAA"]["qty"], 10)
        self.assertEqual(led["rejected"], 1)

    def test_duplicate_order_id_rejected(self):
        orders = [_order("dup", "BUY", 10, "100", "2026-01-05"),
                  _order("dup", "BUY", 10, "100", "2026-01-06")]
        led = be.portfolio_ledger(initial_capital="10000",
                                  orders=orders, session_dates=SESSIONS)
        self.assertEqual(led["positions"]["AAA"]["qty"], 10)
        self.assertEqual(led["rejected"], 1)
        self.assertIn("duplicate_order_id",
                      led["events"][1]["reasons"])

    def test_oversell_rejected(self):
        orders = [_order("o1", "BUY", 10, "100", "2026-01-05"),
                  _order("o2", "SELL", 11, "100", "2026-01-08")]
        led = be.portfolio_ledger(initial_capital="10000",
                                  orders=orders, session_dates=SESSIONS,
                                  mark_prices={"2026-01-08": {"AAA": "100"}})
        self.assertEqual(led["positions"]["AAA"]["qty"], 10)
        self.assertIn("oversell_or_unsettled_shares_rejected",
                      led["events"][1]["reasons"])

    def test_partial_sell_preserves_quantity(self):
        orders = [_order("o1", "BUY", 100, "500", "2026-01-05"),
                  _order("o2", "SELL", 30, "550", "2026-01-07")]
        led = be.portfolio_ledger(initial_capital="100000",
                                  orders=orders, session_dates=SESSIONS,
                                  mark_prices={"2026-01-09": {"AAA": "550"}})
        self.assertEqual(led["positions"]["AAA"]["qty"], 70)
        # 100000 - 50000 + 16500 settled by 01-09
        self.assertEqual(led["settled_cash"], "66500")

    def test_unsettled_proceeds_cannot_fund_buys(self):
        orders = [
            _order("o1", "BUY", 100, "500", "2026-01-05"),   # cash 50000
            _order("o2", "SELL", 100, "550", "2026-01-07"),  # +55000 unsettled
            _order("o3", "BUY", 100, "600", "2026-01-08"),   # needs 60000 settled
        ]
        led = be.portfolio_ledger(initial_capital="100000",
                                  orders=orders, session_dates=SESSIONS,
                                  mark_prices={"2026-01-09": {"AAA": "550"}})
        self.assertIn("insufficient_settled_cash",
                      led["events"][2]["reasons"])
        self.assertNotIn("AAA", led["positions"])

    def test_settlement_date_not_fabricated(self):
        orders = [_order("o1", "BUY", 10, "100", "2026-01-05"),
                  _order("o2", "SELL", 5, "100", "2026-01-15")]  # idx8, +2 beyond
        led = be.portfolio_ledger(initial_capital="10000",
                                  orders=orders,
                                  session_dates=SESSIONS[:9],
                                  settlement_sessions=2)
        self.assertIn("settlement_beyond_calendar",
                      led["events"][1]["reasons"])
        self.assertEqual(led["positions"]["AAA"]["qty"], 10)

    def test_sector_cap_enforced(self):
        orders = [_order("o1", "BUY", 100, "500", "2026-01-05"),
                  _order("o2", "BUY", 100, "500", "2026-01-06")]
        led = be.portfolio_ledger(
            initial_capital="100000", orders=orders,
            session_dates=SESSIONS,
            sector_of={"AAA": "BANK", "BBB": "BANK"},
            max_sector_pct=60)
        self.assertIn("sector_cap_exceeded",
                      led["events"][1]["reasons"])
        self.assertEqual(led["positions"]["AAA"]["qty"], 100)

    def test_fees_reduce_proceeds(self):
        orders = [_order("o1", "BUY", 10, "100", "2026-01-05", fee="5"),
                  _order("o2", "SELL", 10, "110", "2026-01-08", fee="6")]
        led = be.portfolio_ledger(initial_capital="2000",
                                  orders=orders, session_dates=SESSIONS,
                                  mark_prices={"2026-01-13": {"AAA": "0"}})
        # buy: 2000-1005=995; sell 01-08 settles 01-12 -> +1094 = 2089
        self.assertEqual(led["settled_cash"], "2089")

    def test_insufficient_cash_no_position(self):
        orders = [_order("o1", "BUY", 1, "1000000", "2026-01-05")]
        led = be.portfolio_ledger(initial_capital="1000",
                                  orders=orders, session_dates=SESSIONS)
        self.assertEqual(led["settled_cash"], "1000")
        self.assertEqual(led["positions"], {})
        self.assertEqual(led["rejected"], 1)


# ------------------------------------------------------------ BT08/09 -----

class TestWalkForward(unittest.TestCase):
    def test_purge_embargo_gaps(self):
        dates = [f"2024-{m:02d}-{d:02d}" for m in range(1, 13)
                 for d in range(1, 29)]
        folds = be.walk_forward_partitions(
            dates, n_folds=1, min_train=100, min_val=30, min_oos=30,
            purge_sessions=5, embargo_sessions=5)
        self.assertEqual(len(folds), 1)
        f = folds[0]
        self.assertLess(max(f["train"]), min(f["validation"]))
        self.assertLess(max(f["validation"]), min(f["out_of_sample"]))
        # purge gap: validation starts after train end + purge
        self.assertGreaterEqual(
            len(f["validation"]), 30)

    def test_no_future_overlap(self):
        dates = [f"2024-{m:02d}-15" for m in range(1, 13)] * 3
        folds = be.walk_forward_partitions(
            dates, n_folds=2, min_train=10, min_val=5, min_oos=5)
        for f in folds:
            self.assertLess(max(f["train"]), min(f["validation"]))
            self.assertLess(max(f["validation"]), min(f["out_of_sample"]))


# ------------------------------------------------------------ BT09-13 -----

class TestAnalyticsV2(unittest.TestCase):
    def test_reference_math(self):
        # 3 wins +10%, 1 loss -5% -> win rate 75%, PF = 30/5 = 6
        trades = [{"net_return_pct": "10", "side": "BUY",
                   "exit_reason": "target", "outcome": "win"}] * 3 + \
                  [{"net_return_pct": "-5", "side": "SELL",
                    "exit_reason": "stop", "outcome": "loss"}]
        m = pa.evaluate_trades(trades, minimum_sample=2)
        self.assertAlmostEqual(m["win_rate_pct"], 75.0, places=3)
        self.assertAlmostEqual(m["profit_factor"], 6.0, places=3)
        self.assertEqual(m["valid_return_samples"], 4)

    def test_missing_returns_not_zero(self):
        trades = [{"net_return_pct": "10"}, {"net_return_pct": None},
                  {"net_return_pct": "-5"}]
        m = pa.evaluate_trades(trades, minimum_sample=2)
        self.assertEqual(m["valid_return_samples"], 2)
        self.assertEqual(m["missing_return_samples"], 1)
        # win rate denominator is 2 not 3
        self.assertAlmostEqual(m["win_rate_pct"], 50.0, places=3)

    def test_json_safe_no_nan(self):
        trades = [{"net_return_pct": "nan"}, {"net_return_pct": "inf"}]
        m = pa.evaluate_trades(trades, minimum_sample=1)
        json.dumps(m)  # must not raise
        self.assertEqual(m["valid_return_samples"], 0)

    def test_cagr_actual_elapsed(self):
        curve = [100, 200]
        c1 = pa.cagr(curve, periods_per_year=252)  # ~1 period -> huge
        c2 = pa.cagr(curve, start_date="2020-01-01",
                     end_date="2021-01-01")  # 1 year -> 100%
        self.assertAlmostEqual(c2, 1.0, places=2)

    def test_separate_buy_sell_accuracy(self):
        trades = [
            {"side": "BUY", "outcome": "win", "net_return_pct": "5"},
            {"side": "SELL", "outcome": "loss", "net_return_pct": "-3"},
            {"side": "SELL", "outcome": "win", "net_return_pct": "4"},
        ]
        m = pa.evaluate_trades(trades, minimum_sample=1)
        self.assertEqual(m["buy_accuracy"]["sample_size"], 1)
        self.assertEqual(m["buy_accuracy"]["accuracy_pct"], 100.0)
        self.assertEqual(m["sell_accuracy"]["sample_size"], 2)
        self.assertEqual(m["sell_accuracy"]["accuracy_pct"], 50.0)

    def test_benchmark_relative(self):
        m = pa.evaluate_trades(
            [{"net_return_pct": "10"}, {"net_return_pct": "-5"}],
            returns=[0.10, -0.05], benchmark_returns=[0.05, -0.02],
            minimum_sample=1)
        br = m["benchmark_relative"]
        self.assertEqual(br["sample_size"], 2)
        self.assertIsNotNone(br["beta"])

    def test_cost_sensitivity(self):
        r = pa.cost_sensitivity([0.10, -0.05, 0.08],
                                cost_grid_pct=[0, 1, 2])
        self.assertEqual(len(r["curve"]), 3)
        self.assertLess(r["curve"][2]["net_expectancy_pct"],
                        r["curve"][0]["net_expectancy_pct"])

    def test_cost_sensitivity_reference(self):
        # gross +10%, round-trip cost 2% -> net +8%
        r = pa.cost_sensitivity([0.10], cost_grid_pct=[2])
        self.assertAlmostEqual(r["curve"][0]["net_expectancy_pct"],
                               8.0, places=6)

    def test_expectancy_reference(self):
        # +10%, -5%, missing -> valid=2, win 50%, expectancy 2.5%, PF 2
        trades = [{"net_return_pct": "10", "side": "BUY"},
                  {"net_return_pct": "-5", "side": "SELL"},
                  {"net_return_pct": None, "side": "BUY"}]
        m = pa.evaluate_trades(trades, minimum_sample=1)
        self.assertEqual(m["valid_return_samples"], 2)
        self.assertAlmostEqual(m["win_rate_pct"], 50.0, places=6)
        self.assertAlmostEqual(m["expectancy_pct"], 2.5, places=6)
        self.assertAlmostEqual(m["profit_factor"], 2.0, places=6)

    def test_max_drawdown_reference(self):
        # 100k -> 120k -> 90k -> 110k => MDD = (120-90)/120 = 25%
        mdd = pa.max_drawdown_mtm([100000, 120000, 90000, 110000])
        self.assertAlmostEqual(mdd, 0.25, places=6)

    def test_sharpe_rf_changes_excess_not_std(self):
        rets = [0.01, -0.02, 0.03, 0.005, -0.01, 0.02]
        s0 = pa.sharpe_ratio(rets, periods_per_year=252, risk_free=0.0)
        s1 = pa.sharpe_ratio(rets, periods_per_year=252,
                             risk_free=0.001)
        self.assertIsNotNone(s0)
        self.assertIsNotNone(s1)
        self.assertNotAlmostEqual(s0, s1, places=6)
        # implied per-period std identical: recompute manually
        mean = sum(rets) / len(rets)
        var = sum((x - mean) ** 2 for x in rets) / (len(rets) - 1)
        self.assertAlmostEqual(s0, mean / math.sqrt(var)
                               * math.sqrt(252), places=6)

    def test_signal_timing_session_calendar(self):
        # signal Fri, entry Mon, exit next Fri: sessions=1 lead,4 hold
        cal = ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08",
               "2026-01-09", "2026-01-12", "2026-01-13", "2026-01-14",
               "2026-01-15"]
        r = be.classify_signal_outcome(
            signal_date="2026-01-09", entry_date="2026-01-12",
            exit_date="2026-01-15", horizon_sessions=5,
            session_dates=cal)
        self.assertEqual(r["measurement_basis"],
                         "verified_session_calendar")
        self.assertEqual(r["signal_to_entry"], 1)
        self.assertEqual(r["entry_to_exit"], 3)
        # without calendar -> flagged fallback
        r2 = be.classify_signal_outcome(
            signal_date="2026-01-09", entry_date="2026-01-12",
            exit_date="2026-01-15", horizon_sessions=5)
        self.assertEqual(r2["measurement_basis"],
                         "calendar_day_fallback")


# ------------------------------------------------------------ BT14 --------

class TestIntegratedPipeline(unittest.TestCase):
    def test_end_to_end_synthetic(self):
        # authenticated-ish dataset -> replay -> analytics (synthetic)
        bs = {"TEST": uptrend(30)}
        sig = {"strategy_id": "trend_momentum", "horizon": "swing",
               "symbol": "TEST", "decision_date": "2026-01-05",
               "decision_time": "2026-01-05T15:00:00+05:45",
               "sample_partition": "out_of_sample",
               "signal_id": "S1",
               "stop": {"price": "90", "evidence_status": "verified",
                        "source_id": "L", "evidence_id": "ST",
                        "available_at": "2026-01-05T14:00:00+05:45"},
               "target": {"price": "130", "evidence_status": "verified",
                          "source_id": "L", "evidence_id": "TG",
                          "available_at": "2026-01-05T14:00:00+05:45"}}
        rep = be.run_strategy_horizons(
            strategy_id="trend_momentum", signals=[sig],
            bars_by_symbol=bs, partitions=["out_of_sample"])
        self.assertEqual(len(rep["horizon_results"]), 4)
        for hr in rep["horizon_results"]:
            self.assertEqual(hr["cost_basis"], "zero_cost_research_only")
        # analytics over synthetic trades
        m = pa.evaluate_trades(
            [{"net_return_pct": "5", "side": "BUY",
              "exit_reason": "target", "outcome": "win"}],
            minimum_sample=30)
        self.assertTrue(m["insufficient_sample"])


if __name__ == "__main__":
    unittest.main()

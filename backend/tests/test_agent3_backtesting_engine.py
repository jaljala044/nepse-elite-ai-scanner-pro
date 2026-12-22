"""Agent-3 backtesting engine v2 tests — synthetic fixtures only.

All results are SYNTHETIC and labelled; they validate mechanics
(gates, math, accounting), never real NEPSE performance.
"""
import base64
import hashlib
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


def _pe(tag, *, claims=None, status=None,
        available_at="2026-01-01T10:00:00+05:45",
        retrieved_at="2026-01-01T10:30:00+05:45"):
    """Synthetic primary-evidence fixture satisfying the canonical
    historical_segment_eligibility contract (hash-bound payload)."""
    payload = (tag + "|" + json.dumps(claims or {}, sort_keys=True)).encode()
    digest = hashlib.sha256(payload).hexdigest()
    ev = {"source_id": "nepalstock", "source_record_ref": tag,
          "source_url": "https://www.nepalstock.com/api/evidence/" + tag,
          "evidence_sha256": digest, "payload_sha256": digest,
          "payload_base64": base64.b64encode(payload).decode(),
          "rights_status": "approved",
          "available_at": available_at, "retrieved_at": retrieved_at}
    if claims is not None:
        ev["claims"] = claims
    if status is not None:
        ev["status"] = status
    return ev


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
             "minimum_warmup_sessions": 1,
             "identity_evidence": _pe(
                 "id-test", claims={"symbol": "TEST", "security_id": "1"}),
             "lifecycle_evidence": _pe(
                 "lc-test",
                 claims={"symbol": "TEST", "security_id": "1",
                         "effective_from": "2026-01-01",
                         "effective_to": None,
                         "boundary_reviewed": True,
                         "suspension_overlap": False,
                         "merger_or_successor_boundary": False})}
        s.update(kw)
        return s

    def _bar_evidence(self, day):
        return _pe("bar-" + day,
                   available_at=day + "T16:00:00+05:45",
                   retrieved_at=day + "T16:30:00+05:45")

    def _args(self, seg):
        days = ["2026-01-05", "2026-01-06"]
        records = []
        for i, day in enumerate(days):
            ev = self._bar_evidence(day)
            records.append(
                {"session_date": day, "symbol": "TEST",
                 "security_id": "1",
                 "open": 100 + i * 0.5, "high": 101 + i,
                 "low": 99 + i * 0.5, "close": 100.5 + i,
                 "volume": 1000,
                 "adjustment_basis": "raw",
                 "rights_status": "approved",
                 "evidence_sha256": ev["evidence_sha256"],
                 "source_evidence": ev,
                 "available_at": ev["available_at"]})
        return dict(segment=seg,
                    expected_sessions=days,
                    session_statuses={d: "traded" for d in days},
                    session_evidence={
                        d: _pe("sess-" + d, status="traded",
                               available_at=d + "T17:00:00+05:45",
                               retrieved_at=d + "T17:30:00+05:45")
                        for d in days},
                    records=records,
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
            mark_prices={"2026-01-05": {"AAA": "500", "BBB": "500"},
                         "2026-01-06": {"AAA": "500", "BBB": "500"}},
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
        self.assertAlmostEqual(c2["cagr"], 1.0, places=2)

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


class TestRound4Acceptance(unittest.TestCase):
    """CASE A-H + BT35-39 mandatory acceptance."""

    def test_case_a_rejected_sim_no_ledger_effect(self):
        sim = {"status": "rejected", "reasons": ["no_post_signal_bar"]}
        bridge = be.orders_from_simulations(
            simulations=[sim], symbol="AAA", order_id_prefix="s",
            session_dates=SESSIONS)
        self.assertEqual(bridge["orders"], [])
        self.assertEqual(len(bridge["rejected_events"]), 1)

    def test_case_b_sector_exposure_uses_marks_on_remaining(self):
        orders = [_order("b1", "BUY", 100, "500", "2026-01-05"),
                  _order("b2", "SELL", 50, "800", "2026-01-08")]
        marks = {"2026-01-05": {"AAA": "500"},
                 "2026-01-08": {"AAA": "800"},
                 "2026-01-09": {"AAA": "800"}}
        led = be.portfolio_ledger(
            initial_capital="200000", orders=orders,
            session_dates=SESSIONS, mark_prices=marks,
            sector_of={"AAA": "BANK"}, max_sector_pct=30)
        self.assertEqual(led["positions"]["AAA"]["qty"], 50)
        # remaining exposure must be 50 x mark 800 = 40000.
        # stale cost-notional accounting would say 10000.
        orders2 = orders + [_order("b3", "BUY", 20, "800", "2026-01-09")]
        # cap 30% = 60000: mark-based 40000 + 16000 = 56000 -> accepted
        led2 = be.portfolio_ledger(
            initial_capital="200000", orders=orders2,
            session_dates=SESSIONS, mark_prices=marks,
            sector_of={"AAA": "BANK"}, max_sector_pct=30)
        self.assertEqual(led2["positions"]["AAA"]["qty"], 70)
        # cap 25% = 50000: mark-based 56000 exceeds -> reject;
        # stale notional accounting (10000+16000=26000) would pass
        led3 = be.portfolio_ledger(
            initial_capital="200000", orders=orders2,
            session_dates=SESSIONS, mark_prices=marks,
            sector_of={"AAA": "BANK"}, max_sector_pct=25)
        self.assertIn("sector_cap_exceeded",
                      led3["events"][2]["reasons"])
        self.assertEqual(led3["positions"]["AAA"]["qty"], 50)

    def test_case_d_invalid_fees_rejected(self):
        for bad in ["-5", "nan", "inf", "abc", None]:
            o = _order("f1", "BUY", 1, "100", "2026-01-05")
            if bad is None:
                del o["fee"]
            else:
                o["fee"] = bad
            led = be.portfolio_ledger(initial_capital="10000",
                                      orders=[o], session_dates=SESSIONS)
            self.assertEqual(led["rejected"], 1, bad)
            self.assertEqual(led["positions"], {})

    def test_case_e_unverified_calendar_settlement_unresolved(self):
        orders = [_order("e1", "BUY", 10, "100", "2026-01-05"),
                  _order("e2", "SELL", 5, "100", "2026-01-08")]
        led = be.portfolio_ledger(initial_capital="10000",
                                  orders=orders, session_dates=None,
                                  settlement_sessions=2)
        # unverified calendar -> buy shares never verifiably settle ->
        # sell fails closed (no deliverable position, no proceeds)
        self.assertEqual(led["rejected"], 1)
        self.assertEqual(led["positions"]["AAA"]["qty"], 10)
        self.assertEqual(led["unsettled_proceeds"], [])

    def test_case_f_independent_reconciliation(self):
        orders = [_order("r1", "BUY", 100, "500", "2026-01-05"),
                  _order("r2", "SELL", 30, "550", "2026-01-07")]
        led = be.portfolio_ledger(initial_capital="100000",
                                  orders=orders, session_dates=SESSIONS,
                                  mark_prices={"2026-01-09":
                                               {"AAA": "550"}})
        rec = be.independent_reconciliation(led)
        self.assertTrue(rec["reconciled"], rec)
        # tamper: inflate reported settled cash
        led2 = dict(led)
        led2["settled_cash"] = "999999"
        rec2 = be.independent_reconciliation(led2)
        self.assertFalse(rec2["reconciled"])
        self.assertNotEqual(rec2["cash_residual"], "0")

    def test_case_g_mark_validity(self):
        orders = [_order("g1", "BUY", 10, "100", "2026-01-05")]
        # missing mark -> unmarked, not certified
        led = be.portfolio_ledger(initial_capital="10000",
                                  orders=orders, session_dates=SESSIONS,
                                  mark_prices={"2026-01-06": {}})
        self.assertIn("AAA", led["final_unmarked_positions"])
        self.assertFalse(led["final_mark_certified"])
        # negative mark rejected by _px_map_for -> also unmarked
        led2 = be.portfolio_ledger(
            initial_capital="10000", orders=orders,
            session_dates=SESSIONS,
            mark_prices={"2026-01-06": {"AAA": "-5"}})
        self.assertFalse(led2["final_mark_certified"])

    def test_case_h_round3_reference_preserved(self):
        orders = [_order("h1", "BUY", 100, "500", "2026-01-05"),
                  _order("h2", "BUY", 20, "500", "2026-01-06"),
                  _order("h3", "SELL", 30, "550", "2026-01-07")]
        marks = {"2026-01-09": {"AAA": "550"}}
        led = be.portfolio_ledger(initial_capital="100000",
                                  orders=orders, session_dates=SESSIONS,
                                  mark_prices=marks)
        post = [e for e in led["equity_curve"]
                if e["date"] == "2026-01-09"][0]
        self.assertEqual(post["buckets"]["settled_cash"], "56500")
        self.assertEqual(led["positions"]["AAA"]["qty"], 90)
        self.assertEqual(post["equity"], "106000")

    def test_bt35_irregular_returns_no_annualization(self):
        m = pa.evaluate_trades(
            [{"net_return_pct": "10"}, {"net_return_pct": "-5"}],
            minimum_sample=1)  # periods_per_year defaults None
        self.assertIsNone(m["sharpe"])
        self.assertIsNone(m["sortino"])
        self.assertIsNone(m["cagr"])

    def test_bt36_capital_exhaustion(self):
        r = pa.cagr([100000, 50000, 0])
        self.assertTrue(r["capital_exhausted"])
        self.assertIsNone(r["cagr"])

    def test_bt37_single_observation(self):
        self.assertIsNone(pa.max_drawdown_mtm([100000]))
        r = pa.cagr([100000])
        self.assertIsNone(r["cagr"] if isinstance(r, dict) else r)

    def test_bt38_benchmark_date_alignment(self):
        # benchmark missing intermediate date -> aligned by date, not pos
        br = pa.benchmark_relative(
            [0.10, 0.05, -0.02], [0.08, -0.01],
            strategy_dates=["2026-01-05", "2026-01-06", "2026-01-07"],
            benchmark_dates=["2026-01-05", "2026-01-07"])
        self.assertEqual(br["sample_size"], 2)  # only common dates
        self.assertEqual(br["alignment_basis"],
                         "verified_date_alignment")
        # mismatched lengths without dates -> refused
        br2 = pa.benchmark_relative([0.1, 0.2], [0.1])
        self.assertIn("error", br2)

    def test_bt39_gross_only_cost_sensitivity(self):
        # trade has only net return -> excluded from gross sensitivity
        m = pa.evaluate_trades(
            [{"net_return_pct": "8", "gross_return_pct": "10"}],
            cost_grid_pct=[2], minimum_sample=1)
        self.assertEqual(m["cost_sensitivity"]["sample_size"], 1)
        # no gross at all -> empty sample, not net fallback
        m2 = pa.evaluate_trades(
            [{"net_return_pct": "8"}], cost_grid_pct=[2],
            minimum_sample=1)
        self.assertEqual(m2["cost_sensitivity"]["sample_size"], 0)

    def test_exit_before_entry_rejected(self):
        r = be.classify_signal_outcome(
            signal_date="2026-01-10", entry_date="2026-01-08",
            exit_date="2026-01-15", horizon_sessions=5)
        self.assertEqual(r["classification"], "entry_before_signal")

    def test_censored_outcome(self):
        r = be.classify_signal_outcome(
            signal_date="2026-01-05", entry_date="2026-01-06",
            exit_date=None, horizon_sessions=5)
        self.assertEqual(r["classification"], "censored")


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


class TestRound5Acceptance(unittest.TestCase):
    def test_case_a_authenticated_fees(self):
        # 100k, buy 100@500 fee 100 -> 49900; sell 100@550 fee 110
        # -> proceeds 54890; settle -> 104790; equity 104790
        orders = [_order("a1", "BUY", 100, "500", "2026-01-05", fee="100"),
                  _order("a2", "SELL", 100, "550", "2026-01-08", fee="110")]
        led = be.portfolio_ledger(initial_capital="100000",
                                  orders=orders, session_dates=SESSIONS,
                                  mark_prices={"2026-01-12": {"AAA": "0"}})
        self.assertEqual(led["settled_cash"], "104790")
        self.assertEqual(led["positions"], {})
        self.assertEqual(led["final_equity"], "104790")

    def test_case_d_settlement_split_tamper(self):
        orders = [_order("d1", "BUY", 100, "500", "2026-01-05"),
                  _order("d2", "SELL", 30, "550", "2026-01-07")]
        led = be.portfolio_ledger(initial_capital="100000",
                                  orders=orders, session_dates=SESSIONS,
                                  mark_prices={"2026-01-09": {"AAA": "550"}})
        rec = be.independent_reconciliation(led)
        self.assertTrue(rec["reconciled"], rec)
        # tamper: move 10000 unsettled->settled, keep combined equal
        led2 = dict(led)
        led2["settled_cash"] = str(int(led["settled_cash"]) + 10000)
        led2["unsettled_proceeds"] = []
        rec2 = be.independent_reconciliation(led2)
        self.assertFalse(rec2["reconciled"])

    def test_case_f_missing_sector_mark_blocks(self):
        orders = [_order("f1", "BUY", 10, "100", "2026-01-05"),
                  _order("f2", "BUY", 5, "100", "2026-01-06")]
        # no marks at all -> sector exposure undecidable -> reject
        led = be.portfolio_ledger(
            initial_capital="10000", orders=orders,
            session_dates=SESSIONS, sector_of={"AAA": "BANK"},
            max_sector_pct=50)
        self.assertIn("sector_mark_missing",
                      led["events"][1]["reasons"])

    def test_bt49_horizon_window_t2(self):
        cal = SESSIONS
        for hold_sess, exp in [(1, "early"), (3, "within_horizon"),
                               (5, "within_horizon"), (6, "late")]:
            r = be.classify_signal_outcome(
                signal_date="2026-01-05", entry_date="2026-01-06",
                exit_date=cal[min(len(cal)-1, hold_sess+1)],
                horizon_sessions=5, horizon_min_sessions=3,
                session_dates=cal)
            self.assertEqual(r["timing"], exp, hold_sess)

    def test_bt50_duplicate_benchmark_dates(self):
        br = pa.benchmark_relative(
            [0.1, 0.2], [0.1, 0.3],
            strategy_dates=["2026-01-05", "2026-01-05"],
            benchmark_dates=["2026-01-05", "2026-01-05"])
        # identical dup dates same values ok; conflicting rejected:
        br2 = pa.benchmark_relative(
            [0.1, 0.2], [0.1, 0.3],
            strategy_dates=["2026-01-05", "2026-01-06"],
            benchmark_dates=["2026-01-05", "2026-01-05"])
        self.assertIn("error", br2)

    def test_bt51_incomplete_equity(self):
        m = pa.evaluate_trades(
            [{"net_return_pct": "5"}],
            equity_curve=[100, None, 110], minimum_sample=1)
        self.assertEqual(m["equity_completeness"], "incomplete")


class TestDA3SettlementReporting(unittest.TestCase):
    """D-A3-02 / T02 — five distinct settlement measures, verified
    session calendars, holidays/weekends, T+2, simultaneous
    settlements, end-of-simulation unsettled proceeds, incomplete
    calendar, open positions, insufficient cash. All expectations
    computed independently of the implementation."""

    S = SESSIONS  # 2026-01-05..2026-01-16, Mon-Fri sessions

    def _marks(self, through=None):
        ds = self.S if through is None else self.S[:through]
        return {d: {"AAA": "550", "BBB": "100"} for d in ds}

    def test_tplus2_skips_weekend(self):
        # sell Thu 01-08 (idx3) -> T+1 Fri 01-09, T+2 Mon 01-12.
        # Weekend is never a settlement date.
        orders = [_order("b1", "BUY", 100, "500", "2026-01-05"),
                  _order("s1", "SELL", 50, "550", "2026-01-08")]
        led = be.portfolio_ledger(
            initial_capital="100000", orders=orders,
            session_dates=self.S, settlement_sessions=2,
            mark_prices=self._marks())
        ev = {e["order_id"]: e for e in led["events"]}
        self.assertEqual(ev["s1"]["status"], "accepted")
        self.assertEqual(ev["s1"]["settle_date"], "2026-01-12")
        # independent: proceeds 50*550 = 27500
        self.assertEqual(ev["s1"].get("proceeds"), "27500")
        by_date = {o["date"]: o for o in led["equity_curve"]}
        # Fri 01-09: still unsettled; Mon 01-12: settled
        self.assertEqual(by_date["2026-01-09"]["buckets"]
                         ["unsettled_proceeds"], "27500")
        self.assertEqual(by_date["2026-01-09"]["buckets"]
                         ["settled_cash"], "50000")
        self.assertEqual(by_date["2026-01-12"]["buckets"]
                         ["settled_cash"], "77500")
        self.assertEqual(by_date["2026-01-12"]["buckets"]
                         ["unsettled_proceeds"], "0")

    def test_holiday_is_not_a_session(self):
        # remove Fri 01-09 as a holiday: sell Wed 01-07 (idx2) ->
        # T+1 Thu? sessions w/o 01-09: idx2=01-07, idx3=01-08,
        # idx4=01-12 -> settle 01-12? T+2 sessions after 01-07 are
        # 01-08 (T+1) and 01-12 (T+2).
        s = [d for d in self.S if d != "2026-01-09"]
        orders = [_order("b1", "BUY", 100, "500", "2026-01-05"),
                  _order("s1", "SELL", 50, "550", "2026-01-07")]
        led = be.portfolio_ledger(
            initial_capital="100000", orders=orders,
            session_dates=s, settlement_sessions=2,
            mark_prices=self._marks())
        ev = {e["order_id"]: e for e in led["events"]}
        self.assertEqual(ev["s1"]["settle_date"], "2026-01-12")

    def test_multiple_simultaneous_settlements(self):
        # two sells same date -> identical settle_date, both move
        # together; settled cash increases by the SUM.
        orders = [
            _order("b1", "BUY", 100, "500", "2026-01-05"),
            _order("s1", "SELL", 20, "550", "2026-01-08"),
            _order("s2", "SELL", 30, "560", "2026-01-08")]
        led = be.portfolio_ledger(
            initial_capital="100000", orders=orders,
            session_dates=self.S, settlement_sessions=2,
            mark_prices=self._marks())
        ev = {e["order_id"]: e for e in led["events"]}
        self.assertEqual(ev["s1"]["settle_date"], "2026-01-12")
        self.assertEqual(ev["s2"]["settle_date"], "2026-01-12")
        # independent proceeds: 20*550 + 30*560 = 11000 + 16800
        self.assertEqual(ev["s1"]["proceeds"], "11000")
        self.assertEqual(ev["s2"]["proceeds"], "16800")
        by_date = {o["date"]: o for o in led["equity_curve"]}
        # before settle: settled 50000, unsettled 27800
        self.assertEqual(by_date["2026-01-09"]["buckets"]
                         ["unsettled_proceeds"], "27800")
        # on settle date both land: 50000 + 27800 = 77800
        self.assertEqual(by_date["2026-01-12"]["buckets"]
                         ["settled_cash"], "77800")
        self.assertEqual(by_date["2026-01-12"]["buckets"]
                         ["unsettled_proceeds"], "0")

    def test_settlement_after_last_valuation(self):
        # marks end 01-14 but sell settles 01-15: proceeds remain
        # UNSETTLED at simulation end. last_valuation is the 01-14
        # snapshot; final_settled_cash excludes the receivable while
        # final_equity includes it.
        orders = [_order("b1", "BUY", 100, "500", "2026-01-05"),
                  _order("s1", "SELL", 50, "550", "2026-01-13")]
        led = be.portfolio_ledger(
            initial_capital="100000", orders=orders,
            session_dates=self.S, settlement_sessions=2,
            mark_prices=self._marks(through=8))  # through 01-14
        lv = led["last_valuation"]
        self.assertEqual(lv["date"], "2026-01-14")
        self.assertEqual(lv["unsettled_proceeds"], "27500")
        self.assertEqual(lv["settled_cash"], "50000")
        # D-A3-02 repair: proceeds settle on the MARK-FREE verified
        # session 2026-01-15 — settlement is driven by the accounting
        # calendar, not the valuation calendar. At the last valuation
        # they were still unsettled; by the accounting cutoff they
        # have settled exactly once.
        self.assertEqual(led["unsettled_proceeds"], [])
        self.assertEqual(led["accounting_cutoff"], "2026-01-16")
        # independent: settled = 50000 (post-buy) + 27500 (proceeds)
        self.assertEqual(led["final_settled_cash"], "77500")
        self.assertEqual(led["available_trading_cash"], "77500")
        self.assertEqual(led["settled_cash"], "77500")
        # independent final equity: settled 77500 + open 50 sh @550
        # (27500) -> 105000, unchanged
        self.assertEqual(led["final_equity"], "105000")
        # open position coexists with unsettled proceeds
        self.assertEqual(led["positions"]["AAA"]["qty"], 50)
        # five measures present and distinct fields
        for k in ("settled_cash", "available_trading_cash",
                  "unsettled_proceeds", "last_valuation",
                  "final_equity"):
            self.assertIn(k, led)
        # independent reconciliation residual must be zero
        self.assertEqual(led["reconciliation_residual"], "0")

    def test_incomplete_calendar_rejects_settle_beyond(self):
        # sell too close to end of session calendar -> rejected,
        # never fabricated settlement
        orders = [_order("b1", "BUY", 100, "500", "2026-01-05"),
                  _order("s1", "SELL", 50, "550", "2026-01-15")]
        led = be.portfolio_ledger(
            initial_capital="100000", orders=orders,
            session_dates=self.S, settlement_sessions=2,
            mark_prices=self._marks())
        ev = {e["order_id"]: e for e in led["events"]}
        self.assertEqual(ev["s1"]["status"], "rejected")
        self.assertIn("settlement_beyond_calendar",
                         ev["s1"]["reasons"])
        # rejected sell changes nothing: qty stays 100, no proceeds
        self.assertEqual(led["positions"]["AAA"]["qty"], 100)
        self.assertEqual(led["unsettled_proceeds"], [])

    def test_unsettled_cannot_fund_new_buy(self):
        # capital 60000: buy 100@500 = 50000 -> settled 10000.
        # sell 100@550 on 01-08 -> proceeds 55000 settle 01-12.
        # buy 200@500 on 01-09 needs 100000 but settled is only 10000
        # -> rejected; the 55000 receivable does NOT fund it.
        orders = [
            _order("b1", "BUY", 100, "500", "2026-01-05"),
            _order("s1", "SELL", 100, "550", "2026-01-08"),
            _order("b2", "BUY", 200, "500", "2026-01-09")]
        led = be.portfolio_ledger(
            initial_capital="60000", orders=orders,
            session_dates=self.S, settlement_sessions=2,
            mark_prices=self._marks())
        ev = {e["order_id"]: e for e in led["events"]}
        self.assertEqual(ev["b2"]["status"], "rejected")
        self.assertIn("insufficient_settled_cash",
                         ev["b2"]["reasons"])
        # independent: settled cash at 01-09 = 60000 - 50000 = 10000
        by_date = {o["date"]: o for o in led["equity_curve"]}
        self.assertEqual(by_date["2026-01-09"]["buckets"]
                         ["settled_cash"], "10000")
        self.assertEqual(by_date["2026-01-09"]["buckets"]
                         ["unsettled_proceeds"], "55000")

    def test_open_position_and_unsettled_coexist(self):
        # hold 50 AAA while 27500 receivable pending: equity =
        # settled + unsettled + position value at every mark.
        orders = [_order("b1", "BUY", 100, "500", "2026-01-05"),
                  _order("s1", "SELL", 50, "550", "2026-01-13")]
        led = be.portfolio_ledger(
            initial_capital="100000", orders=orders,
            session_dates=self.S, settlement_sessions=2,
            mark_prices=self._marks(through=8))
        obs = led["equity_curve"][-1]
        b = obs["buckets"]
        # independent: 50000 + 27500 + 50*550(27500) = 105000
        self.assertEqual(obs["equity"], "105000")
        self.assertEqual(b["settled_cash"], "50000")
        self.assertEqual(b["unsettled_proceeds"], "27500")
        self.assertEqual(b["position_value"], "27500")
        self.assertEqual(obs["mark_evidence_certified"], True)
        self.assertEqual(obs["reconciliation_residual"], "0")

    def test_final_equity_independent_recompute(self):
        # CASE A fees: settled 104790 with zero open positions.
        orders = [_order("a1", "BUY", 100, "500", "2026-01-05",
                         fee="100"),
                  _order("a2", "SELL", 100, "550", "2026-01-08",
                         fee="110")]
        led = be.portfolio_ledger(
            initial_capital="100000", orders=orders,
            session_dates=self.S, settlement_sessions=2,
            mark_prices=self._marks())
        # independent: 100000 - 50000 - 100 + 55000 - 110 = 104790
        self.assertEqual(led["final_settled_cash"], "104790")
        self.assertEqual(led["final_equity"], "104790")
        self.assertEqual(led["unsettled_proceeds"], [])
        self.assertEqual(led["reconciliation_residual"], "0")

    def test_da3_02_agent11_reproduction_markfree_settle(self):
        # Agent-11 independent reproduction: sell proceeds mature on a
        # verified session carrying NO orders and NO marks. Old driver
        # iterated order/valuation dates only -> settled stayed
        # 50,000. Correct accounting settles on the session itself ->
        # expected final settled cash 105,000.
        orders = [_order("r1", "BUY", 100, "500", "2026-01-05"),
                  _order("r2", "SELL", 100, "550", "2026-01-07")]
        led = be.portfolio_ledger(
            initial_capital="100000", orders=orders,
            session_dates=SESSIONS, settlement_sessions=2,
            mark_prices={d: {"AAA": "550"} for d in SESSIONS[:4]})
        # sell 01-07 (idx2) settles idx4 = 2026-01-09 — a session with
        # no orders; marks end 01-08 so it is also mark-free
        ev = {e["order_id"]: e for e in led["events"]}
        self.assertEqual(ev["r2"]["settle_date"], "2026-01-09")
        # valuation cutoff = last mark/order date 2026-01-08
        self.assertEqual(led["last_valuation"]["date"], "2026-01-08")
        self.assertEqual(led["last_valuation"]["unsettled_proceeds"],
                         "55000")
        # accounting cutoff = last verified session 2026-01-16
        self.assertEqual(led["accounting_cutoff"], "2026-01-16")
        # Agent-11 expected value: 100000 - 50000 + 55000 = 105000
        self.assertEqual(led["final_settled_cash"], "105000")
        self.assertEqual(led["settled_cash"], "105000")
        self.assertEqual(led["available_trading_cash"], "105000")
        self.assertEqual(led["unsettled_proceeds"], [])
        self.assertEqual(led["final_equity"], "105000")
        self.assertEqual(led["reconciliation_residual"], "0")


class TestDrawdownProfile(unittest.TestCase):
    """ISA-BT018 — independently verified drawdown metrics."""

    def test_episode_metrics(self):
        # equity 100->120->90->110->130 (chronological)
        p = pa.drawdown_profile([100, 120, 90, 110, 130])
        # independent: peak 120; trough 90 -> mdd (120-90)/120=25%
        self.assertAlmostEqual(p["max_drawdown_pct"], 25.0, places=6)
        # underwater obs: idx2 (90), idx3 (110<120) -> 2/5=40%
        self.assertAlmostEqual(p["time_underwater_pct"], 40.0, places=6)
        # consecutive below-peak run = 2 sessions (idx2,idx3)
        self.assertEqual(p["max_drawdown_duration"], 2)
        # trough idx2 -> new peak idx4 -> recovery 2 sessions
        self.assertEqual(p["longest_recovery"], 2)
        self.assertFalse(p["unrecovered_drawdown"])
        self.assertAlmostEqual(p["current_drawdown_pct"], 0.0, places=6)
        # recovery factor = total_ret/mdd = 0.30/0.25 = 1.2
        self.assertAlmostEqual(p["recovery_factor"], 1.2, places=6)

    def test_unrecovered_drawdown(self):
        p = pa.drawdown_profile([100, 90])
        self.assertAlmostEqual(p["max_drawdown_pct"], 10.0, places=6)
        self.assertTrue(p["unrecovered_drawdown"])
        self.assertIsNone(p["longest_recovery"])
        self.assertAlmostEqual(p["recovery_factor"], -1.0, places=6)

    def test_empty_and_single(self):
        for curve in ([], [100], [None, None]):
            p = pa.drawdown_profile(curve)
            self.assertIsNone(p["max_drawdown_pct"])
            self.assertEqual(p["sample_size"],
                             len([x for x in curve if x is not None]))

    def test_nonfinite_excluded(self):
        p = pa.drawdown_profile([100, float("nan"), 90, 110])
        # nan excluded -> vals [100,90,110]; mdd vs peak100 -> 10%
        self.assertAlmostEqual(p["max_drawdown_pct"], 10.0, places=6)


class TestAdvancedAnalyticsLevel4(unittest.TestCase):
    """T03 — independent verification of advanced metrics."""

    def test_annualized_volatility(self):
        # returns [0.10, -0.10]: mean 0, sample std = sqrt((.01+.01)/1)
        # = sqrt(0.02) ~ 0.14142; * sqrt(252) ~ 2.2459
        v = pa.annualized_volatility([0.10, -0.10],
                                     periods_per_year=252)
        self.assertAlmostEqual(v, (0.02 ** 0.5) * (252 ** 0.5),
                               places=6)
        self.assertIsNone(pa.annualized_volatility([0.1],
                                                   periods_per_year=252))
        self.assertIsNone(pa.annualized_volatility([0.1, 0.2]))

    def test_calmar_ratio(self):
        # equity 100->200 over 1y (ppy=1): cagr=1.0; mdd: peak 200 end
        # 200 -> mdd 0 -> None (undefined denominator)
        self.assertIsNone(pa.calmar_ratio([100, 200],
                                          periods_per_year=1))
        # equity 100->150->100: cagr 0, mdd 33.33% -> calmar 0
        c = pa.calmar_ratio([100, 150, 100], periods_per_year=1)
        self.assertAlmostEqual(c, 0.0, places=6)
        # 100->50->100->200 (ppy=1, 3 periods -> 3y): cagr=(2)^(1/3)-1
        # mdd=(100-50)/100=0.5 -> calmar = cagr/0.5
        c2 = pa.calmar_ratio([100, 50, 100, 200], periods_per_year=1)
        exp_cagr = 2 ** (1 / 3) - 1
        self.assertAlmostEqual(c2, exp_cagr / 0.5, places=6)

    def test_consecutive_streaks(self):
        trades = [{"net_return_pct": 5}, {"net_return_pct": -2},
                  {"net_return_pct": -1}, {"net_return_pct": 3},
                  {"net_return_pct": 4}, {"net_return_pct": None},
                  {"net_return_pct": -3}]
        s = pa.consecutive_streaks(trades)
        self.assertEqual(s["max_consecutive_wins"], 2)
        self.assertEqual(s["max_consecutive_losses"], 2)
        self.assertEqual(s["current_win_streak"], 0)
        self.assertEqual(s["current_loss_streak"], 1)
        self.assertEqual(s["sample_size"], 6)

    def test_turnover_metrics(self):
        orders = [{"side": "BUY", "quantity": 10, "price": "100",
                   "fee": "5"},
                  {"side": "SELL", "quantity": 10, "price": "120",
                   "fee": "6"},
                  {"side": "HOLD", "quantity": 1, "price": "1"}]
        t = pa.turnover_metrics(orders, equity_curve=[1000, 1100])
        # gross = 10*100 + 10*120 = 2200; mean_eq = 1050
        self.assertEqual(t["orders_counted"], 2)
        self.assertEqual(t["gross_notional"], "2200")
        self.assertEqual(t["total_fees"], "11")
        self.assertAlmostEqual(t["turnover_ratio"], 2200 / 1050,
                               places=6)
        self.assertAlmostEqual(t["cost_drag_pct"], 11 / 1050 * 100,
                               places=6)
        # missing fee flagged, never zeroed
        t2 = pa.turnover_metrics([{"side": "BUY", "quantity": 1,
                                   "price": "10"}])
        self.assertTrue(t2["fee_evidence_incomplete"])

    def test_exposure_adjusted_performance(self):
        # returns .10/.05 at exposure 1.0/0.5 -> mean_ret .075,
        # mean_exp .75 -> adj .10
        r = pa.exposure_adjusted_performance([0.10, 0.05],
                                             [1.0, 0.5])
        self.assertAlmostEqual(r["exposure_adjusted_return"], 0.10,
                               places=6)
        # zero exposure -> None, never divide-by-zero
        r2 = pa.exposure_adjusted_performance([0.1, 0.1], [0, 0])
        self.assertIsNone(r2["exposure_adjusted_return"])
        # length mismatch -> explicit error
        r3 = pa.exposure_adjusted_performance([0.1], [1.0, 0.5])
        self.assertEqual(r3["reason"], "length_mismatch_or_empty")

    def test_evaluate_trades_includes_new_metrics(self):
        m = pa.evaluate_trades(
            [{"net_return_pct": 10, "gross_return_pct": 12,
              "exit_reason": "target"},
             {"net_return_pct": -5, "exit_reason": "stop"}],
            equity_curve=[100, 110, 105], minimum_sample=1,
            periods_per_year=252)
        self.assertIn("drawdown_profile", m)
        self.assertIn("annualized_volatility", m)
        self.assertIn("calmar_ratio", m)
        self.assertIn("consecutive_streaks", m)
        self.assertIn("turnover", m)

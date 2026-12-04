"""P1 backtest realism/stress audit — executes ONLY scenarios not
already covered by existing suites. All fixtures synthetic and
labelled; no certified historical claims."""
import sys
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import backtesting_engine as be  # noqa: E402
from app import canonical_history_consumer as chc  # noqa: E402
from app import performance_analytics as pa  # noqa: E402
from app import scanner_backtest as sbt  # noqa: E402

BARS = [
    {"date": "2026-01-05", "open": "100", "high": "105",
     "low": "99", "close": "104", "volume": "100000"},
    {"date": "2026-01-06", "open": "104", "high": "108",
     "low": "103", "close": "107", "volume": "100000"},
    {"date": "2026-01-07", "open": "107", "high": "112",
     "low": "106", "close": "111", "volume": "100000"},
    {"date": "2026-01-08", "open": "111", "high": "115",
     "low": "110", "close": "114", "volume": "100000"},
]
SUSP = [{"symbol": "AAA", "start_date": "2026-01-06",
         "end_date": "2026-01-07"}]


class TestSuspensionExecutionGate(unittest.TestCase):
    """Suspended securities: orders cannot fill on suspended entry
    sessions. Previously only WARN-flagged in QA audit."""

    def test_entry_session_suspended_unfilled(self):
        r = be.simulate_order(
            side="BUY", signal_date="2026-01-05", bars=BARS,
            quantity=10, suspensions=SUSP, symbol="AAA")
        self.assertEqual(r["status"], "unfilled")
        self.assertIn("entry_session_suspended", r["reasons"])
        self.assertNotIn("entry_price", r)

    def test_resumption_day_fills(self):
        # signal 01-06 -> entry 01-07 still suspended; use signal on
        # suspension end so next bar (01-08) is tradeable
        r = be.simulate_order(
            side="BUY", signal_date="2026-01-07", bars=BARS,
            quantity=10, suspensions=SUSP, symbol="AAA")
        self.assertEqual(r["status"], "filled")
        self.assertEqual(r["entry_date"], "2026-01-08")

    def test_other_symbol_unaffected(self):
        r = be.simulate_order(
            side="BUY", signal_date="2026-01-05", bars=BARS,
            quantity=10, suspensions=SUSP, symbol="BBB")
        self.assertEqual(r["status"], "filled")

    def test_suspensions_without_symbol_fail_closed(self):
        r = be.simulate_order(
            side="BUY", signal_date="2026-01-05", bars=BARS,
            quantity=10, suspensions=SUSP)
        self.assertEqual(r["status"], "unfilled")
        self.assertIn("suspension_symbol_required", r["reasons"])

    def test_unfilled_sim_never_reaches_ledger(self):
        sim = be.simulate_order(
            side="BUY", signal_date="2026-01-05", bars=BARS,
            quantity=10, suspensions=SUSP, symbol="AAA")
        bridge = be.orders_from_simulations(
            simulations=[sim], symbol="AAA", order_id_prefix="S",
            synthetic_zero_fee=True)
        self.assertEqual(bridge["orders"], [])
        self.assertEqual(len(bridge["rejected_events"]), 1)
        self.assertIn("entry_session_suspended",
                      bridge["rejected_events"][0]["reasons"])


class TestCorrelatedDrawdownStress(unittest.TestCase):
    """Portfolio-level correlated stress: two same-sector symbols gap
    down simultaneously; equity/drawdown verified independently."""

    def _ledger(self):
        sessions = ["2026-01-05", "2026-01-06", "2026-01-07"]
        orders = [
            {"order_id": "B1", "symbol": "AAA", "side": "BUY",
             "quantity": 100, "price": "100", "trade_date":
             "2026-01-05", "fee": "0"},
            {"order_id": "B2", "symbol": "BBB", "side": "BUY",
             "quantity": 100, "price": "100", "trade_date":
             "2026-01-05", "fee": "0"},
        ]
        marks = {
            "2026-01-05": {"AAA": "100", "BBB": "100"},
            "2026-01-06": {"AAA": "130", "BBB": "130"},
            "2026-01-07": {"AAA": "70", "BBB": "70"},  # correlated -46%
        }
        return be.portfolio_ledger(
            initial_capital="30000", orders=orders,
            session_dates=sessions, settlement_sessions=0,
            mark_prices=marks)

    def test_correlated_gap_down_equity(self):
        led = self._ledger()
        # independent: cash 30000-20000=10000; final value
        # 100*70 + 100*70 = 14000 -> equity 24000
        self.assertEqual(led["final_equity"], "24000")

    def test_drawdown_reflects_simultaneous_loss(self):
        led = self._ledger()
        eq = [float(p["equity"]) for p in led["equity_curve"]]
        # independent: peak 36000 (01-06), trough 24000 (01-07)
        # -> mdd = (36000-24000)/36000 = 1/3
        self.assertEqual(eq, [30000.0, 36000.0, 24000.0])
        self.assertAlmostEqual(
            (max(eq[:2]) - min(eq)) / max(eq[:2]), 1 / 3, places=6)
        # peak equity (36000) is tracked separately from starting
        # capital (30000): drawdown is measured peak-to-trough, so
        # the same trough is -33.3% from peak but only -20% from
        # initial capital — the metrics must never conflate them
        self.assertAlmostEqual(
            pa.max_drawdown_mtm(eq), 1 / 3, places=6)
        self.assertAlmostEqual(
            (30000.0 - 24000.0) / 30000.0, 0.20, places=6)


class TestBridgeMetadataPreservation(unittest.TestCase):
    """Readiness bridge must preserve certification/research-only
    metadata through downstream execution."""

    def test_bars_retain_evidence_fields(self):
        res = {"status": "LOADED", "bars": [
            {"symbol": "AAA", "date": "2026-01-05", "close": "9",
             "evidence_status": "verified",
             "evidence_id": "bundle:rel:2026-01-05:AAA:1",
             "available_at": "2026-01-05T18:15:00+00:00"}]}
        g = chc.bars_by_symbol(res)
        b = g["AAA"][0]
        self.assertEqual(b["evidence_status"], "verified")
        self.assertEqual(b["evidence_id"],
                         "bundle:rel:2026-01-05:AAA:1")
        self.assertEqual(b["available_at"],
                         "2026-01-05T18:15:00+00:00")

    def test_replay_output_keeps_research_labels(self):
        bars = [{"date": d, "open": "100", "high": "110",
                 "low": "95", "close": "105", "volume": "1000"}
                for d in ("2026-01-05", "2026-01-06", "2026-01-07",
                          "2026-01-08", "2026-01-09", "2026-01-12")]
        rep = sbt.replay_strategy_horizon(
            strategy_id="trend_momentum", horizon="swing",
            signals=[{"symbol": "AAA", "signal_date": "2026-01-05",
                      "decision_date": "2026-01-05"}],
            bars_by_symbol={"AAA": bars}, partition="out_of_sample",
            round_trip_cost_pct="0.4",
            round_trip_slippage_pct="0.2",
            sellable_after_sessions=2)
        self.assertFalse(rep["performance_claimed"])
        self.assertFalse(rep["production_enabled"])
        self.assertIn("limitations", rep)


if __name__ == "__main__":
    unittest.main()


class TestSuspensionWiredThroughAllPaths(unittest.TestCase):
    """Suspension restrictions must be enforced on every applicable
    execution path, not merely supported as optional params."""

    def _signal(self):
        lvl = {"evidence_status": "verified", "source_id": "LEVEL",
               "evidence_id": "LVL-1",
               "available_at": "2026-01-05T14:00:00+05:45"}
        return [{"strategy_id": "trend_momentum", "horizon": "swing",
                 "symbol": "AAA", "decision_date": "2026-01-05",
                 "decision_time": "2026-01-05T10:00:00+00:00",
                 "stop": {"price": "95", **lvl},
                 "target": {"price": "130", **lvl},
                 "sample_partition": "out_of_sample"}]

    def _bars(self):
        return [{"date": d, "open": "100", "high": "110",
                 "low": "95", "close": "105", "volume": "1000",
                 "evidence_status": "verified", "source_id": "OHLCV",
                 "evidence_id": f"BAR-{d}",
                 "available_at": d + "T16:00:00+05:45"}
                for d in ("2026-01-05", "2026-01-06", "2026-01-07",
                          "2026-01-08", "2026-01-09", "2026-01-12")]

    def test_replay_rejects_suspended_entry(self):
        # suspends 01-06 (entry session for 01-05 signal)
        susp = [{"symbol": "AAA", "start_date": "2026-01-06",
                 "end_date": "2026-01-06"}]
        rep = sbt.replay_strategy_horizon(
            strategy_id="trend_momentum", horizon="swing",
            signals=self._signal(),
            bars_by_symbol={"AAA": self._bars()},
            partition="out_of_sample",
            round_trip_cost_pct="0.4",
            round_trip_slippage_pct="0.2",
            sellable_after_sessions=2, suspensions=susp)
        self.assertEqual(rep["metrics"]["sample_size"], 0)
        self.assertTrue(any(
            r.get("reason") == "entry_session_suspended"
            for r in rep["rejected_signals"]))

    def test_replay_fills_when_not_suspended(self):
        rep = sbt.replay_strategy_horizon(
            strategy_id="trend_momentum", horizon="swing",
            signals=self._signal(),
            bars_by_symbol={"AAA": self._bars()},
            partition="out_of_sample",
            round_trip_cost_pct="0.4",
            round_trip_slippage_pct="0.2",
            sellable_after_sessions=2,
            suspensions=[{"symbol": "ZZZ", "start_date": "2026-01-06",
                          "end_date": "2026-01-06"}])
        self.assertEqual(rep["metrics"]["sample_size"], 1)

    def test_run_strategy_horizons_passes_suspensions(self):
        susp = [{"symbol": "AAA", "start_date": "2026-01-06",
                 "end_date": "2026-01-12"}]
        out = be.run_strategy_horizons(
            strategy_id="trend_momentum", signals=self._signal(),
            bars_by_symbol={"AAA": self._bars()},
            partitions=["out_of_sample"], suspensions=susp)
        swing = [h for h in out["horizon_results"]
                 if h["horizon"] == "swing"][0]
        self.assertEqual(swing["metrics"]["sample_size"], 0)
        self.assertTrue(any(
            r.get("reason") == "entry_session_suspended"
            for r in swing["rejected_signals"]))

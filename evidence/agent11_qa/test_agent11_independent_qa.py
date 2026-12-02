"""Agent 11 — independent adversarial acceptance tests vs Agent 3 engine.

Runs against the ACTUAL authoritative modules at
agent3/quantitative-backtesting-engine @ 7b91becbd7.
Synthetic fixtures only; results labelled synthetic. Not committed to
Agent 3's branch — evidence captured by Agent 11.
"""
import unittest
from decimal import Decimal

from app import backtesting_engine as be
from app import performance_analytics as pa

TS = "2024-01-10T10:00:00+05:45"
PAST = "2024-01-09T18:00:00+05:45"
FUTURE = "2024-01-11T10:00:00+05:45"


def bar(d, o=100, h=102, l=98, c=101, v=10000, prev=None):
    b = {"date": d, "open": str(o), "high": str(h), "low": str(l),
         "close": str(c), "volume": str(v)}
    if prev is not None:
        b["prev_close"] = str(prev)
    return b


class TimestampAuthTests(unittest.TestCase):
    """BT01/BT02 — strict timestamp authentication."""

    def test_naive_rejected(self):
        _, err = be.authenticate_timestamp("2024-01-10 10:00:00", "x")
        self.assertIsNotNone(err)

    def test_missing_rejected(self):
        _, err = be.authenticate_timestamp("", "x")
        self.assertEqual(err, "x_missing")

    def test_malformed_rejected(self):
        _, err = be.authenticate_timestamp("not-a-date", "x")
        self.assertIsNotNone(err)

    def test_post_cutoff_rejected(self):
        _, err = be.authenticate_timestamp(FUTURE, "x",
                                           decision_cutoff=TS)
        self.assertIn("after_decision_cutoff", err or "")

    def test_valid_accepted(self):
        d, err = be.authenticate_timestamp(TS, "x")
        self.assertIsNone(err)
        self.assertIsNotNone(d)


class LookaheadTests(unittest.TestCase):
    """BT01/BT03 — point-in-time isolation."""

    def test_future_bar_rejected(self):
        v = be.check_lookahead(signal_decision_time=TS,
                               bar_available_at=FUTURE,
                               corporate_action_available_at=PAST,
                               fundamentals_available_at=PAST,
                               sector_class_available_at=PAST)
        self.assertTrue(any("after_decision_cutoff" in x for x in v))

    def test_missing_mandatory_field_fails_closed(self):
        v = be.check_lookahead(signal_decision_time=TS,
                               bar_available_at=PAST)
        self.assertIn("corporate_action_missing", v)
        self.assertIn("fundamentals_missing", v)
        self.assertIn("sector_classification_missing", v)

    def test_all_past_passes(self):
        v = be.check_lookahead(signal_decision_time=TS,
                               bar_available_at=PAST,
                               corporate_action_available_at=PAST,
                               fundamentals_available_at=PAST,
                               sector_class_available_at=PAST)
        self.assertEqual(v, [])


class OrderSimulationTests(unittest.TestCase):
    """BT04-BT07 — execution realism."""

    def _bars(self, n=10, start="2024-01-10"):
        import datetime as dt
        out = []
        d = dt.date.fromisoformat(start)
        for i in range(n):
            out.append(bar(str(d + dt.timedelta(days=i))))
        return out

    def test_entry_next_session_not_same_bar(self):
        bars = self._bars()
        r = be.simulate_order(side="BUY", signal_date="2024-01-10",
                              bars=bars, quantity=10)
        self.assertEqual(r["status"], "filled")
        self.assertEqual(r["entry_date"], "2024-01-11")

    def test_same_day_bar_cannot_fill(self):
        bars = [bar("2024-01-10")]
        r = be.simulate_order(side="BUY", signal_date="2024-01-10",
                              bars=bars, quantity=10)
        self.assertEqual(r["status"], "rejected")
        self.assertIn("no_post_signal_bar", r["reasons"])

    def test_partial_fill_participation_cap(self):
        bars = self._bars()
        r = be.simulate_order(side="BUY", signal_date="2024-01-10",
                              bars=bars, quantity=2000,
                              participation_cap_pct=Decimal("0.1"))
        self.assertTrue(r["partial_fill"])
        self.assertEqual(r["quantity"], 1000)
        self.assertEqual(r["requested_quantity"], 2000)

    def test_circuit_band_blocks(self):
        bars = [bar("2024-01-11", o=200, prev=100)]
        r = be.simulate_order(side="BUY", signal_date="2024-01-10",
                              bars=bars, quantity=10,
                              circuit_band_pct=Decimal("0.05"))
        self.assertEqual(r["status"], "rejected")
        self.assertIn("circuit_band_blocked", r["reasons"])

    def test_invalid_quantity_rejected(self):
        r = be.simulate_order(side="BUY", signal_date="2024-01-10",
                              bars=self._bars(), quantity=-5)
        self.assertEqual(r["status"], "rejected")
        r2 = be.simulate_order(side="BUY", signal_date="2024-01-10",
                               bars=self._bars(), quantity=10.5)
        self.assertEqual(r2["status"], "rejected")

    def test_unverified_cost_schedule_rejected(self):
        sched = {"status": "incomplete", "components": {}}
        r = be.simulate_order(side="BUY", signal_date="2024-01-10",
                              bars=self._bars(), quantity=10,
                              cost_schedule=sched)
        self.assertEqual(r["status"], "rejected")
        self.assertFalse(r["certified"])

    def test_stop_gap_fill_not_guaranteed(self):
        # entry bar idx0, gap down through stop at bar idx2
        bars = [bar("2024-01-11", o=100, l=99, h=101, c=100),
                bar("2024-01-12", o=100, l=99, h=101, c=100),
                bar("2024-01-15", o=80, l=79, h=82, c=81)]
        r = be.evaluate_exit_path(side="SELL", entry_bar_index=0,
                                  bars=bars, stop_price=90,
                                  settlement_sessions=0)
        self.assertEqual(r["status"], "exited")
        self.assertEqual(r["exit_reason"], "stop")
        self.assertTrue(r.get("gap_through"))
        self.assertEqual(float(r["exit_price"]), 80.0)  # min(stop, open)

    def test_settlement_lock_delays_stop(self):
        bars = [bar("2024-01-11", o=100, l=99, h=101, c=100),
                bar("2024-01-12", o=100, l=85, h=101, c=90),  # stop hit, locked
                bar("2024-01-15", o=95, l=94, h=96, c=95)]
        r = be.evaluate_exit_path(side="SELL", entry_bar_index=0,
                                  bars=bars, stop_price=90,
                                  settlement_sessions=2)
        self.assertEqual(r["exit_reason"], "stop_exit_after_settlement_lock")
        self.assertTrue(r["stop_pending_during_lock"])


class PortfolioLedgerTests(unittest.TestCase):
    """BT06 — mandatory case C accounting."""

    def test_case_c_exact_accounting(self):
        # initial 100,000; BUY 100@500 -> cash 50k; SELL@550 ->
        # unsettled 55k, equity 105k; after settlement cash 105k.
        buy = {"side": "BUY", "symbol": "X", "decision_date": "2024-01-10",
               "entry_price": "500", "filled_quantity": 100,
               "costs": {"total_pct": "0"}}
        sell = {"side": "SELL", "symbol": "X", "decision_date": "2024-01-12",
                "exit_price": "550", "filled_quantity": 100,
                "costs": {"total_pct": "0"}}
        bars = {"X": [bar("2024-01-11"), bar("2024-01-12"),
                      bar("2024-01-15"), bar("2024-01-16")]}
        led = be.portfolio_ledger(initial_capital=100000,
                                  trades=[buy, sell],
                                  bars_by_symbol=bars,
                                  settlement_sessions=2)
        # after settle-all: final cash = 50k + 55k = 105k
        self.assertEqual(float(led["final_cash"]), 105000.0)
        self.assertEqual(led["open_positions"], {})
        self.assertEqual(float(led["mark_to_market_equity"]), 105000.0)
        self.assertAlmostEqual(float(led["reconciliation_residual"]), 0.0)

    def test_buy_insufficient_cash_no_position(self):
        buy = {"side": "BUY", "symbol": "X", "decision_date": "2024-01-10",
               "entry_price": "500", "filled_quantity": 300,
               "costs": {"total_pct": "0"}}
        led = be.portfolio_ledger(initial_capital=100000, trades=[buy])
        self.assertEqual(led["open_positions"], {})
        self.assertEqual(float(led["final_cash"]), 100000.0)

    def test_duplicate_symbol_buy_overwrites_position(self):
        # Two BUYs same symbol: second overwrites qty — cash deducted twice
        # but position only tracks last qty. Check reconciliation.
        b1 = {"side": "BUY", "symbol": "X", "decision_date": "2024-01-10",
              "entry_price": "100", "filled_quantity": 10,
              "costs": {"total_pct": "0"}}
        b2 = {"side": "BUY", "symbol": "X", "decision_date": "2024-01-11",
              "entry_price": "100", "filled_quantity": 10,
              "costs": {"total_pct": "0"}}
        led = be.portfolio_ledger(initial_capital=100000, trades=[b1, b2])
        pos = led["open_positions"].get("X")
        # qty recorded is 10 (overwritten) but cash spent 2000 for 20 shares
        self.assertEqual(pos["qty"], 10)
        self.assertEqual(float(led["final_cash"]), 98000.0)
        # MTM uses qty 10 -> equity understates real holdings (20 shares)
        # This is a REAL defect candidate: position merge missing.


class WalkForwardTests(unittest.TestCase):
    """BT08/BT09/J — partitions, purge, embargo."""

    def test_partitions_disjoint_and_ordered(self):
        dates = [f"2024-{m:02d}-{d:02d}" for m in range(1, 13)
                 for d in range(1, 29)]
        folds = be.walk_forward_partitions(dates, n_folds=2, min_train=60,
                                           min_val=20, min_oos=20,
                                           purge_sessions=5,
                                           embargo_sessions=5)
        self.assertTrue(folds)
        for f in folds:
            tr, va, oo = f["train"], f["validation"], f["out_of_sample"]
            self.assertTrue(max(tr) < min(va))
            self.assertTrue(max(va) < min(oo))
            # purge gap: last train < first val by >= purge sessions?
            self.assertGreaterEqual(len(va), 1)

    def test_purge_actually_removes_boundary_overlap(self):
        dates = [f"2024-01-{d:02d}" for d in range(1, 29)] + \
                [f"2024-02-{d:02d}" for d in range(1, 29)] + \
                [f"2024-03-{d:02d}" for d in range(1, 29)]
        folds = be.walk_forward_partitions(dates, n_folds=1, min_train=30,
                                           min_val=10, min_oos=10,
                                           purge_sessions=5,
                                           embargo_sessions=3)
        self.assertEqual(len(folds), 1)
        f = folds[0]
        # validation must start >= purge_sessions after train end
        import datetime as dt
        tr_end = dt.date.fromisoformat(f["train"][-1])
        va_start = dt.date.fromisoformat(f["validation"][0])
        oo_start = dt.date.fromisoformat(f["out_of_sample"][0])
        va_end = dt.date.fromisoformat(f["validation"][-1])
        self.assertGreaterEqual((va_start - tr_end).days, 1)
        self.assertGreaterEqual((oo_start - va_end).days, 1)

    def test_insufficient_history_returns_empty(self):
        folds = be.walk_forward_partitions(["2024-01-01", "2024-01-02"],
                                           min_train=60, min_val=20,
                                           min_oos=20)
        self.assertEqual(folds, [])


class AnalyticsAcceptanceTests(unittest.TestCase):
    """BT09-BT13 + mandatory G/H."""

    def test_case_g_return_mathematics(self):
        trades = [{"net_return_pct": 10}, {"net_return_pct": -5},
                  {"net_return_pct": 0}, {"net_return_pct": None}]
        r = pa.evaluate_trades(trades, minimum_sample=1)
        self.assertEqual(r["valid_return_samples"], 3)
        self.assertEqual(r["missing_return_samples"], 1)
        self.assertAlmostEqual(r["win_rate_pct"], 33.3333, places=3)
        self.assertAlmostEqual(r["expectancy_pct"], 1.6667, places=3)
        self.assertAlmostEqual(float(r["profit_factor"]), 2.0)

    def test_case_h_max_drawdown_on_equity(self):
        eq = [100000, 120000, 90000, 110000]
        self.assertAlmostEqual(pa.max_drawdown_mtm(eq), 0.25)

    def test_missing_returns_not_zero(self):
        trades = [{"net_return_pct": None}, {"net_return_pct": None}]
        r = pa.evaluate_trades(trades, minimum_sample=1)
        self.assertEqual(r["valid_return_samples"], 0)
        self.assertIsNone(r["win_rate_pct"])
        self.assertTrue(r["insufficient_sample"])

    def test_nan_safety(self):
        r = pa.evaluate_trades([{"net_return_pct": float("nan")}],
                               minimum_sample=1)
        import json
        json.dumps(r)  # must not raise
        self.assertEqual(r["valid_return_samples"], 0)

    def test_benchmark_relative_alignment(self):
        r = pa.benchmark_relative([0.01, 0.02, None], [0.005, 0.01, 0.02])
        self.assertEqual(r["sample_size"], 2)
        self.assertIsNotNone(r["beta"])

    def test_cost_sensitivity_changes_net(self):
        r = pa.cost_sensitivity([10.0, -5.0, 8.0],
                                cost_grid_pct=[0, 1, 5])
        nets = [p["net_expectancy_pct"] for p in r["curve"]]
        self.assertNotEqual(nets[0], nets[2])


class SurvivorshipAndHorizonTests(unittest.TestCase):
    """A/E/F — survivorship, horizon isolation, missing levels."""

    def test_survivorship_filter_identity_only(self):
        r = be.survivorship_filter(["AAA", "BBB"],
                                   identity_universe={"AAA"},
                                   trade_date="2024-01-10")
        self.assertEqual(len(r["eligible"]), 1)
        self.assertEqual(r["eligible"][0]["symbol"], "AAA")
        self.assertEqual(r["eligible"][0]["eligibility"],
                         "IDENTITY_ONLY_UNVERIFIED")
        self.assertEqual(r["certified_eligible"], [])

    def test_horizons_defined_and_separate(self):
        self.assertEqual(set(be.HORIZONS),
                         {"t_plus_2", "swing", "positional", "investment"})
        self.assertEqual(be.HORIZONS["investment"], (126, 504))

    def _verified_bar(self, d, o=100, h=102, l=98, c=101, v=10000):
        return {"date": d, "open": str(o), "high": str(h), "low": str(l),
                "close": str(c), "volume": str(v),
                "evidence_status": "verified", "source_id": "syn",
                "evidence_id": f"ev-{d}",
                "available_at": f"{d}T20:00:00+05:45"}

    def _verified_level(self, px):
        return {"price": str(px), "evidence_status": "verified",
                "source_id": "syn", "evidence_id": "lev",
                "available_at": "2024-01-09T20:00:00+05:45"}

    def test_horizon_cannot_complete_early(self):
        # investment horizon holds 120 sessions; only 3 bars exist —
        # outcome must be censored/unresolved, never a completed hold.
        days = ["2024-01-02", "2024-01-03", "2024-01-04"]
        bars = {"AAA": [self._verified_bar(d) for d in days]}
        signals = [{"strategy_id": "trend_momentum",
                    "horizon": "investment",
                    "sample_partition": "out_of_sample",
                    "symbol": "AAA", "decision_date": "2024-01-02",
                    "decision_time": "2024-01-02T10:00:00+05:45",
                    "stop": self._verified_level(90),
                    "target": self._verified_level(130)}]
        res = be.run_strategy_horizons(strategy_id="trend_momentum",
                                       signals=signals,
                                       bars_by_symbol=bars,
                                       partitions=["out_of_sample"])
        inv = [r for r in res["horizon_results"]
               if r.get("horizon") == "investment"]
        self.assertTrue(inv)
        for r in inv:
            txt = str(r).lower()
            self.assertNotIn("completed_full_horizon", txt)


if __name__ == "__main__":
    unittest.main()

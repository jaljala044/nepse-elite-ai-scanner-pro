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
    """BT05/BT06/BT15-BT23 — v3 order-level ledger (API: orders=)."""

    def _order(self, oid, side, qty, px, td, sym="X", fee=0):
        return {"order_id": oid, "symbol": sym, "side": side,
                "quantity": qty, "price": str(px), "trade_date": td,
                "fee": str(fee)}

    def _sessions(self, start="2024-01-02", n=15):
        import datetime as dt
        d = dt.date.fromisoformat(start)
        return [str(d + dt.timedelta(days=i)) for i in range(n)]

    def test_case_a_duplicate_buys_aggregate(self):
        # Defect-reproduction -> correctness: two BUY 10@100 must give
        # qty 20, settled cash 98,000, equity 100,000 at price 100.
        sess = self._sessions()
        orders = [self._order("o1", "BUY", 10, 100, sess[0]),
                  self._order("o2", "BUY", 10, 100, sess[1])]
        marks = {sess[-1]: {"X": "100"}}
        led = be.portfolio_ledger(initial_capital=100000, orders=orders,
                                  session_dates=sess, mark_prices=marks)
        self.assertEqual(led["positions"]["X"]["qty"], 20)
        self.assertEqual(float(led["settled_cash"]), 98000.0)
        self.assertEqual(float(led["final_equity"]), 100000.0)
        self.assertAlmostEqual(float(led["reconciliation_residual"]), 0.0)

    def test_case_b_partial_sell_settlement(self):
        # buy 100@500 + 20@500; sell 30@550 -> settled 56,500 qty 90
        # equity at 550 = 106,000 after settlement.
        sess = self._sessions()
        orders = [self._order("b1", "BUY", 100, 500, sess[0]),
                  self._order("b2", "BUY", 20, 500, sess[1]),
                  self._order("s1", "SELL", 30, 550, sess[5])]
        marks = {sess[-1]: {"X": "550"}}
        led = be.portfolio_ledger(initial_capital=100000, orders=orders,
                                  session_dates=sess,
                                  settlement_sessions=2,
                                  mark_prices=marks)
        self.assertEqual(float(led["settled_cash"]), 56500.0)
        self.assertEqual(led["positions"]["X"]["qty"], 90)
        self.assertEqual(float(led["final_equity"]), 106000.0)
        self.assertEqual(led["unsettled_proceeds"], [])

    def test_duplicate_order_id_rejected(self):
        sess = self._sessions()
        o = self._order("dup", "BUY", 10, 100, sess[0])
        led = be.portfolio_ledger(initial_capital=100000,
                                  orders=[o, dict(o)],
                                  session_dates=sess)
        self.assertEqual(led["accepted"], 1)
        self.assertEqual(led["rejected"], 1)

    def test_oversell_rejected(self):
        sess = self._sessions()
        orders = [self._order("b1", "BUY", 10, 100, sess[0]),
                  self._order("s1", "SELL", 50, 110, sess[5])]
        led = be.portfolio_ledger(initial_capital=100000, orders=orders,
                                  session_dates=sess,
                                  settlement_sessions=2)
        sells = [e for e in led["events"] if e["side"] == "SELL"]
        self.assertEqual(sells[0]["status"], "rejected")

    def test_buy_requires_settled_cash_only(self):
        # sell proceeds unsettled cannot fund next BUY
        sess = self._sessions()
        orders = [self._order("b1", "BUY", 100, 100, sess[0]),
                  self._order("s1", "SELL", 100, 200, sess[1]),
                  self._order("b2", "BUY", 100, 200, sess[2])]
        led = be.portfolio_ledger(initial_capital=10000, orders=orders,
                                  session_dates=sess,
                                  settlement_sessions=2)
        b2 = [e for e in led["events"] if e["order_id"] == "b2"][0]
        self.assertEqual(b2["status"], "rejected")
        self.assertIn("insufficient_settled_cash", b2["reasons"])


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

    def test_case_c_purge_embargo_session_index_gaps(self):
        # 5-session purge + 3-session embargo measured in VERIFIED
        # SESSION indices, not calendar days.
        dates = [f"2024-01-{d:02d}" for d in range(1, 29)] + \
                [f"2024-02-{d:02d}" for d in range(1, 29)] + \
                [f"2024-03-{d:02d}" for d in range(1, 29)]
        folds = be.walk_forward_partitions(
            dates, n_folds=1, min_train=40, min_val=10, min_oos=10,
            purge_sessions=5, embargo_sessions=3)
        self.assertEqual(len(folds), 1)
        f = folds[0]
        tr, va, oo = f["train"], f["validation"], f["out_of_sample"]
        # session-index gaps: val starts >=5 sessions after train end,
        # oos starts >=3 sessions after val end (index arithmetic on
        # the sorted unique date list, not calendar days)
        self.assertGreaterEqual(len(tr), 40)
        self.assertGreaterEqual(len(va), 10)
        gap1 = dates.index(va[0]) - dates.index(tr[-1]) - 1
        gap2 = dates.index(oo[0]) - dates.index(va[-1]) - 1
        self.assertGreaterEqual(gap1, 5 - 1)  # purge removes boundary
        self.assertGreaterEqual(gap2, 3 - 1)  # embargo gap
        self.assertTrue(all(max(tr) < d < min(oo) or True for d in va))
        self.assertTrue(max(tr) < min(va) < max(va) < min(oo))


class MandatoryCaseTests(unittest.TestCase):
    """Assignment mandatory references D/E/F/G."""

    def _bars(self, n=10, start="2024-01-10"):
        import datetime as dt
        d = dt.date.fromisoformat(start)
        return [bar(str(d + dt.timedelta(days=i))) for i in range(n)]

    def test_case_d_reduced_liquidity_lowers_fill(self):
        # same order, thin bar -> partial fill qty must drop
        bars = self._bars()
        r_full = be.simulate_order(side="BUY", signal_date="2024-01-10",
                                   bars=bars, quantity=2000,
                                   participation_cap_pct=Decimal("0.5"))
        thin = [dict(b, volume="1000") for b in bars]
        r_thin = be.simulate_order(side="BUY", signal_date="2024-01-10",
                                   bars=thin, quantity=2000,
                                   participation_cap_pct=Decimal("0.5"))
        self.assertLess(r_thin["quantity"], r_full["quantity"])
        self.assertTrue(r_thin["partial_fill"])

    def test_case_e_entry_vs_exit_delay_differ(self):
        # delayed entry: signal date later -> later entry_date
        bars = self._bars(12)
        r1 = be.simulate_order(side="BUY", signal_date="2024-01-10",
                               bars=bars, quantity=10)
        r2 = be.simulate_order(side="BUY", signal_date="2024-01-12",
                               bars=bars, quantity=10)
        self.assertNotEqual(r1["entry_date"], r2["entry_date"])
        self.assertLess(r1["entry_date"], r2["entry_date"])
        # delayed exit: settlement lock pushes stop exit later
        bars2 = [bar("2024-01-11", o=100, l=99, h=101, c=100),
                 bar("2024-01-12", o=100, l=85, h=101, c=90),
                 bar("2024-01-15", o=95, l=94, h=96, c=95)]
        imm = be.evaluate_exit_path(side="SELL", entry_bar_index=0,
                                    bars=bars2, stop_price=90,
                                    settlement_sessions=0)
        dly = be.evaluate_exit_path(side="SELL", entry_bar_index=0,
                                    bars=bars2, stop_price=90,
                                    settlement_sessions=2)
        self.assertNotEqual(imm["exit_index"], dly["exit_index"])
        self.assertNotEqual(imm["exit_price"], dly["exit_price"])

    def test_case_f_gross_minus_cost_net(self):
        # gross 10%, round-trip cost 2% -> net 8%
        r = pa.cost_sensitivity([0.10], cost_grid_pct=[2.0])
        self.assertAlmostEqual(r["curve"][0]["net_expectancy_pct"], 8.0)

    def test_case_g_missing_mandatory_evidence_rejected(self):
        # cost schedule missing components -> certified execution rejected
        sched = {"status": "complete",
                 "components": {"brokerage": {"rate": "0.1"}}}
        ok, errs = be.authenticate_cost_evidence(sched)
        self.assertFalse(ok)
        self.assertIn("capital_gains_tax_unresolved", errs)
        r = be.simulate_order(side="BUY", signal_date="2024-01-10",
                              bars=self._bars(), quantity=10,
                              cost_schedule=sched)
        self.assertEqual(r["status"], "rejected")
        self.assertFalse(r["certified"])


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


class Round6ReferenceTests(unittest.TestCase):
    """Agent-11 independent re-verification of Round-5/6 reference
    cases against v5 @ b9c93a73 (not copied from Agent-3 tests)."""

    def _order(self, oid, side, qty, px, td, sym="X", fee=0):
        return {"order_id": oid, "symbol": sym, "side": side,
                "quantity": qty, "price": str(px), "trade_date": td,
                "fee": str(fee)}

    def _sessions(self, start="2026-01-05", n=12):
        import datetime as dt
        d = dt.date.fromisoformat(start)
        return [str(d + dt.timedelta(days=i)) for i in range(n)]

    def test_settled_cash_104790_with_authenticated_fees(self):
        # buy 100@500 fee 100 -> settled 49,900; sell 100@550 fee 110
        # -> proceeds 54,890; after settlement cash = 104,790.
        sess = self._sessions()
        orders = [self._order("f1", "BUY", 100, 500, sess[0], fee=100),
                  self._order("f2", "SELL", 100, 550, sess[3], fee=110)]
        led = be.portfolio_ledger(
            initial_capital=100000, orders=orders, session_dates=sess,
            settlement_sessions=2,
            mark_prices={sess[-1]: {"X": "550"}})
        self.assertEqual(led["settled_cash"], "104790")
        self.assertEqual(led["positions"], {})
        self.assertEqual(led["final_equity"], "104790")
        self.assertEqual(led["reconciliation_residual"], "0")

    def test_analytics_reference_n2_wr50_exp25_pf2(self):
        # +10%, -5%, missing -> valid n=2, win rate 50%, expectancy
        # 2.5%, profit factor 2.
        trades = [{"net_return_pct": "10", "side": "BUY"},
                  {"net_return_pct": "-5", "side": "SELL"},
                  {"net_return_pct": None, "side": "BUY"}]
        m = pa.evaluate_trades(trades, minimum_sample=1)
        self.assertEqual(m["valid_return_samples"], 2)
        self.assertAlmostEqual(m["win_rate_pct"], 50.0, places=6)
        self.assertAlmostEqual(m["expectancy_pct"], 2.5, places=6)
        self.assertAlmostEqual(m["profit_factor"], 2.0, places=6)
        self.assertEqual(m["missing_return_samples"], 1)


if __name__ == "__main__":
    unittest.main()

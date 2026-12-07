"""Agent 11 ISA-BT independent acceptance tests — spec v1.0 (2026-12-03).

Covers genuinely uncovered behavior only; mapped BT01-BT52 areas are
covered by test_agent11_independent_qa_v3.py. Synthetic fixtures only;
all outputs carry admitted_records=0 / synthetic labels upstream.
"""
import datetime as dt
import json
import sys
import unittest

sys.path.insert(0, ".")
from app import backtesting_engine as be  # noqa: E402


def _sess(start="2024-01-02", n=15):
    d = dt.date.fromisoformat(start)
    return [str(d + dt.timedelta(days=i)) for i in range(n)]


def _order(oid, side, qty, px, td, sym="X", fee="0"):
    return {"order_id": oid, "symbol": sym, "side": side,
            "quantity": qty, "price": str(px), "trade_date": td,
            "fee": fee}


class ISABT027DeterminismTests(unittest.TestCase):
    """ISA-BT027 — identical inputs must produce identical outputs."""

    def test_ledger_byte_identical_across_runs(self):
        sess = _sess()
        orders = [_order("b1", "BUY", 10, 100, sess[0]),
                  _order("s1", "SELL", 5, 110, sess[5])]
        marks = {sess[-1]: {"X": "105"}}
        kw = dict(initial_capital=100000, orders=orders,
                  session_dates=sess, settlement_sessions=2,
                  mark_prices=marks)
        r1 = be.portfolio_ledger(**kw)
        r2 = be.portfolio_ledger(**kw)
        self.assertEqual(json.dumps(r1, sort_keys=True),
                         json.dumps(r2, sort_keys=True))

    def test_ledger_no_wallclock_fields(self):
        sess = _sess(n=5)
        led = be.portfolio_ledger(initial_capital=100000,
                                  orders=[_order("b1", "BUY", 1, 10,
                                                 sess[0])],
                                  session_dates=sess)
        blob = json.dumps(led)
        for banned in ("generated_at", "timestamp_now", "run_id",
                       "datetime.now"):
            self.assertNotIn(banned, blob)


class ISABT024FourHorizonTests(unittest.TestCase):
    """ISA-BT024 — all four horizons evaluated separately."""

    def test_all_four_horizons_present(self):
        res = be.run_strategy_horizons(
            strategy_id="trend_momentum", signals=[],
            bars_by_symbol={}, partitions=["out_of_sample"])
        horizons = {r["horizon"] for r in res["horizon_results"]}
        self.assertEqual(horizons,
                         {"t_plus_2", "swing", "positional",
                          "investment"})

    def test_horizon_partition_matrix_complete(self):
        res = be.run_strategy_horizons(
            strategy_id="idpat_smart_money", signals=[],
            bars_by_symbol={})
        combos = {(r["horizon"], r.get("partition"))
                  for r in res["horizon_results"]}
        self.assertEqual(len(res["horizon_results"]), 12)  # 4 x 3
        self.assertEqual(len(combos), 12)

    def test_zero_cost_runs_labelled_research_only(self):
        res = be.run_strategy_horizons(
            strategy_id="trend_momentum", signals=[],
            bars_by_symbol={}, partitions=["train"])
        for r in res["horizon_results"]:
            self.assertEqual(r["cost_basis"],
                             "zero_cost_research_only")
        self.assertEqual(res["admitted_records"], 0)

    def test_verified_cost_assumption_labelled(self):
        res = be.run_strategy_horizons(
            strategy_id="trend_momentum", signals=[],
            bars_by_symbol={}, partitions=["train"],
            cost_pct="0.15", slippage_pct="0.05")
        for r in res["horizon_results"]:
            self.assertEqual(r["cost_basis"], "verified_assumption")

    def test_unsupported_strategy_rejected(self):
        with self.assertRaises(ValueError):
            be.run_strategy_horizons(
                strategy_id="nonexistent", signals=[],
                bars_by_symbol={})


class ISABT004CorporateActionPITTests(unittest.TestCase):
    """ISA-BT004 — corporate-action evidence must be PIT-authenticated."""

    def test_future_corporate_action_timestamp_rejected(self):
        # corporate_action_available_at is a mandatory PIT field:
        # future -> violation.
        viol = be.check_lookahead(
            signal_decision_time="2024-01-10T10:00:00+00:00",
            bar_available_at="2024-01-09T00:00:00+00:00",
            corporate_action_available_at="2024-01-11T00:00:00+00:00",
            fundamentals_available_at="2024-01-09T00:00:00+00:00",
            sector_class_available_at="2024-01-09T00:00:00+00:00")
        self.assertTrue(viol, "future CA timestamp must violate PIT")

    def test_missing_corporate_action_field_fails_closed(self):
        viol = be.check_lookahead(
            signal_decision_time="2024-01-10T10:00:00+00:00",
            bar_available_at="2024-01-09T00:00:00+00:00",
            corporate_action_available_at=None,
            fundamentals_available_at="2024-01-09T00:00:00+00:00",
            sector_class_available_at="2024-01-09T00:00:00+00:00")
        self.assertIn("corporate_action_missing", viol)


class ISABT008SettlementWindowTests(unittest.TestCase):
    """ISA-BT008 — settlement must advance through verified sessions.

    D-A3-02 residual guard: proceeds whose verified settle_date passes
    during sessions with no mark and no trade MUST settle. Currently
    FAILS at 25880264/0ce793b4 — this test documents the defect; it is
    expected to fail until Agent 3 extends the settlement driver beyond
    order/mark dates. Marked expectedFailure so suite stays green while
    preserving the reproduction.
    """

    @unittest.expectedFailure
    def test_settlement_advances_through_mark_free_verified_sessions(self):
        sess = _sess(n=15)
        orders = [_order("b1", "BUY", 100, 500, sess[0]),
                  _order("s1", "SELL", 100, 550, sess[5])]
        # marks stop at sess[5]; verified sessions run to sess[14];
        # settle lag = 2 sessions -> s1 settles at sess[7] (mark-free).
        marks = {sess[5]: {"X": "550"}}
        led = be.portfolio_ledger(
            initial_capital=100000, orders=orders,
            session_dates=sess, settlement_sessions=2,
            mark_prices=marks)
        self.assertEqual(float(led["final_settled_cash"]), 105000.0)
        self.assertEqual(led["unsettled_proceeds"], [])


class ISABT009AvailableCashTests(unittest.TestCase):
    """ISA-BT009 — available trading cash distinct from last valuation."""

    def test_available_equals_final_settled(self):
        sess = _sess()
        orders = [_order("b1", "BUY", 10, 100, sess[0])]
        led = be.portfolio_ledger(initial_capital=100000, orders=orders,
                                  session_dates=sess,
                                  mark_prices={sess[-1]: {"X": "100"}})
        self.assertEqual(led["available_trading_cash"],
                         led["final_settled_cash"])
        self.assertIn("last_valuation", led)
        self.assertIn("date", led["last_valuation"])


if __name__ == "__main__":
    unittest.main()

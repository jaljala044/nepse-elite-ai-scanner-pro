"""Level-4 T01 — independent D-A3-02 accounting closure.

Extends the Agent-11 105,000 reproduction (already a passing regression
in test_agent3_backtesting_engine) with the remaining required cases:
partial execution settlement, multiple settlements on one session,
accounting-cutoff restrictions, unsettled proceeds beyond the
valuation cutoff, no future-session leakage, and missing-calendar
fail-closed behavior. All expectations independently computed.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_agent3_backtesting_engine import SESSIONS, _order  # noqa: E402
from app import backtesting_engine as be  # noqa: E402

SESS = SESSIONS  # 2026-01-05..2026-01-16 verified sessions


def _marks(syms=("AAA",), through=None, px="550"):
    ds = SESS if through is None else SESS[:through]
    return {d: {s: px for s in syms} for d in ds}


class TestDA3ClosureLevel4(unittest.TestCase):
    """Each case reconciles final equity independently."""

    def test_settlement_after_last_valuation(self):
        # Sell on the LAST valuation date; proceeds settle two sessions
        # later on mark-free verified sessions. Valuation cutoff !=
        # accounting cutoff; final settled cash still reaches full
        # proceeds because the driver covers all verified sessions.
        orders = [_order("b1", "BUY", 100, "500", "2026-01-05"),
                  _order("s1", "SELL", 100, "550", "2026-01-14")]
        marks = _marks(through=8)  # marks only through 2026-01-14
        led = be.portfolio_ledger(
            initial_capital="100000", orders=orders,
            session_dates=SESS, settlement_sessions=2,
            mark_prices=marks)
        # sell idx7 (01-14) settles idx9 = 2026-01-16 — mark-free
        ev = {e["order_id"]: e for e in led["events"]}
        self.assertEqual(ev["s1"]["settle_date"], "2026-01-16")
        self.assertEqual(led["last_valuation"]["date"], "2026-01-14")
        # independent: 100000 - 50000 + 55000 = 105000
        self.assertEqual(led["final_settled_cash"], "105000")
        self.assertEqual(led["unsettled_proceeds"], [])
        self.assertEqual(led["final_equity"], "105000")

    def test_settlement_after_partial_execution(self):
        # Partial fill via participation cap: request 100, bar volume
        # allows only 40 -> only 40 shares settle and only 40*550
        # proceeds arrive. Nothing is settled for the unfilled 60.
        bars = [{"date": d, "open": "500", "high": "510",
                 "low": "490", "close": "505", "volume": "100"}
                for d in SESS[:4]]
        sim = be.simulate_order(
            side="BUY", signal_date="2026-01-05", bars=bars,
            quantity=100, participation_cap_pct="0.4",
            cost_schedule=None)
        self.assertEqual(sim["status"], "filled")
        self.assertTrue(sim["partial_fill"])
        self.assertEqual(sim["quantity"], 40)
        # bridge into ledger orders; fee missing -> must supply
        # synthetic zero fee explicitly (no fabricated fee)
        sim["fee"] = "0"
        sim["side"] = "BUY"
        sim["entry_date"] = sim["entry_date"]
        bridge = be.orders_from_simulations(
            simulations=[sim], symbol="AAA", order_id_prefix="P",
            synthetic_zero_fee=True)
        self.assertEqual(len(bridge["orders"]), 1)
        o = bridge["orders"][0]
        self.assertEqual(o["quantity"], 40)
        self.assertEqual(o["side"], "BUY")
        led = be.portfolio_ledger(
            initial_capital="100000", orders=bridge["orders"],
            session_dates=SESS, settlement_sessions=2,
            mark_prices=_marks())
        # independent: 100000 - 40*500 = 80000 settled after buy settles
        ev = led["events"][0]
        self.assertEqual(ev["status"], "accepted")
        self.assertEqual(led["positions"]["AAA"]["qty"], 40)
        # sell the 40 at 550 on 01-08 (buy settles idx3 = 01-08, so
        # shares are sellable that session) -> proceeds 22000
        sell = _order("ps", "SELL", 40, "550", "2026-01-08")
        led2 = be.portfolio_ledger(
            initial_capital="100000",
            orders=bridge["orders"] + [sell],
            session_dates=SESS, settlement_sessions=2,
            mark_prices=_marks())
        # buy settles idx3 (01-08); sell 01-08 settles idx5 (01-12)
        # independent: 100000 - 20000 + 22000 = 102000
        self.assertEqual(led2["final_settled_cash"], "102000")
        self.assertEqual(led2["positions"], {})
        self.assertEqual(led2["reconciliation_residual"], "0")

    def test_multiple_settlements_one_session(self):
        # Two sells with the SAME settle date both land on that session;
        # no ordering dependence, no double count.
        orders = [_order("b1", "BUY", 100, "500", "2026-01-05"),
                  _order("b2", "BUY", 50, "500", "2026-01-06"),
                  _order("s1", "SELL", 30, "550", "2026-01-07"),
                  _order("s2", "SELL", 20, "550", "2026-01-07")]
        led = be.portfolio_ledger(
            initial_capital="100000", orders=orders,
            session_dates=SESS, settlement_sessions=2,
            mark_prices=_marks())
        ev = {e["order_id"]: e for e in led["events"]}
        # both sells trade 01-07 (idx2) -> settle idx4 = 2026-01-09
        self.assertEqual(ev["s1"]["settle_date"], "2026-01-09")
        self.assertEqual(ev["s2"]["settle_date"], "2026-01-09")
        # proceeds 50*550 = 27500 total on one session
        by_date = {o["date"]: o for o in led["equity_curve"]}
        # independent: 100000 - 75000(buys) + 27500 = 52500 settled,
        # positions 100 shares @ remaining cost, marks 550
        self.assertEqual(led["final_settled_cash"], "52500")
        self.assertEqual(led["positions"]["AAA"]["qty"], 100)
        # position cost: 75000 * (100/150 remaining) = 50000
        self.assertEqual(led["positions"]["AAA"]["cost_basis"],
                         "50000")
        # MTM equity: 52500 + 100*550 = 107500
        self.assertEqual(led["final_equity"], "107500")
        self.assertEqual(led["reconciliation_residual"], "0")

    def test_unsettled_proceeds_beyond_valuation_cutoff(self):
        # Sell near the end: proceeds remain unsettled at the last
        # valuation AND at the accounting cutoff if the verified
        # calendar ends before T+2 — but the ledger must never extend
        # settlement past the verified calendar.
        orders = [_order("b1", "BUY", 100, "500", "2026-01-05"),
                  _order("s1", "SELL", 100, "550", "2026-01-14")]
        short_cal = SESS[:9]  # calendar ends 2026-01-15 (idx8)
        led = be.portfolio_ledger(
            initial_capital="100000", orders=orders,
            session_dates=short_cal, settlement_sessions=2,
            mark_prices={d: {"AAA": "550"} for d in short_cal})
        ev = {e["order_id"]: e for e in led["events"]}
        # sell idx7 -> needs idx9 but calendar ends idx8 -> rejected
        self.assertEqual(ev["s1"]["status"], "rejected")
        self.assertIn("settlement_beyond_calendar", ev["s1"]["reasons"])
        # no phantom settlement; position retained
        self.assertEqual(led["positions"]["AAA"]["qty"], 100)
        self.assertEqual(led["unsettled_proceeds"], [])

    def test_no_future_session_leakage(self):
        # An order dated AFTER the last verified session must be
        # rejected — settlement can never be computed into the future.
        orders = [_order("b1", "BUY", 10, "500", "2026-01-05"),
                  _order("sx", "SELL", 10, "550", "2026-01-20")]
        led = be.portfolio_ledger(
            initial_capital="100000", orders=orders,
            session_dates=SESS, settlement_sessions=2,
            mark_prices=_marks())
        ev = {e["order_id"]: e for e in led["events"]}
        self.assertEqual(ev["sx"]["status"], "rejected")
        self.assertIn("trade_date_not_a_verified_session",
                      ev["sx"]["reasons"])
        # non-session weekday (Sat/Sun) also rejected
        orders2 = [_order("b1", "BUY", 10, "500", "2026-01-05"),
                   _order("sy", "SELL", 10, "550", "2026-01-10")]
        led2 = be.portfolio_ledger(
            initial_capital="100000", orders=orders2,
            session_dates=SESS, settlement_sessions=2,
            mark_prices=_marks())
        ev2 = {e["order_id"]: e for e in led2["events"]}
        self.assertEqual(ev2["sy"]["status"], "rejected")

    def test_missing_calendar_fail_closed(self):
        # No verified session calendar: BUY locks shares with
        # settle_date=None forever; SELL cannot compute settlement and
        # is rejected. Cash/positions still reconcile.
        orders = [_order("b1", "BUY", 10, "500", "2026-01-05")]
        led = be.portfolio_ledger(
            initial_capital="100000", orders=orders,
            session_dates=None, settlement_sessions=2,
            mark_prices={"2026-01-05": {"AAA": "500"}})
        ev = led["events"][0]
        self.assertEqual(ev["status"], "accepted")
        # sell attempt: nothing sellable (locked, settle_date None)
        led2 = be.portfolio_ledger(
            initial_capital="100000",
            orders=orders + [_order("s1", "SELL", 10, "550",
                                    "2026-01-06")],
            session_dates=None, settlement_sessions=2,
            mark_prices={"2026-01-05": {"AAA": "500"},
                         "2026-01-06": {"AAA": "550"}})
        ev2 = {e["order_id"]: e for e in led2["events"]}
        self.assertEqual(ev2["s1"]["status"], "rejected")
        self.assertIn("no_settled_position_to_sell", ev2["s1"]["reasons"])

    def test_accounting_cutoff_never_exceeds_calendar(self):
        # accounting_cutoff = last verified session, not last
        # valuation date; driver never settles past it.
        orders = [_order("b1", "BUY", 10, "500", "2026-01-05"),
                  _order("s1", "SELL", 10, "550", "2026-01-07")]
        led = be.portfolio_ledger(
            initial_capital="100000", orders=orders,
            session_dates=SESS, settlement_sessions=2,
            mark_prices={"2026-01-05": {"AAA": "500"},
                         "2026-01-06": {"AAA": "550"},
                         "2026-01-07": {"AAA": "550"}})
        # valuation cutoff 2026-01-07; buy settles idx2 (sellable),
        # sell 01-07 settles idx4 = 01-09
        self.assertEqual(led["last_valuation"]["date"], "2026-01-07")
        self.assertEqual(led["accounting_cutoff"], "2026-01-16")
        ev = {e["order_id"]: e for e in led["events"]}
        self.assertEqual(ev["s1"]["settle_date"], "2026-01-09")
        # independent: 100000 - 5000 + 5500 = 100500
        self.assertEqual(led["final_settled_cash"], "100500")
        self.assertEqual(led["unsettled_proceeds"], [])


if __name__ == "__main__":
    unittest.main()


class TestCancelledOrdersLevel5(unittest.TestCase):
    """T08 — cancelled/unfilled orders never move cash or shares."""

    def test_cancelled_order_recorded_not_applied(self):
        orders = [_order("c1", "BUY", 10, "500", "2026-01-05"),
                  dict(_order("c2", "SELL", 10, "550", "2026-01-08"),
                       status="cancelled")]
        led = be.portfolio_ledger(
            initial_capital="100000", orders=orders,
            session_dates=SESS, settlement_sessions=2,
            mark_prices=_marks())
        ev = {e["order_id"]: e for e in led["events"]}
        self.assertEqual(ev["c2"]["status"], "cancelled")
        # buy still executes; cancelled sell moves nothing
        self.assertEqual(led["positions"]["AAA"]["qty"], 10)
        self.assertEqual(led["unsettled_proceeds"], [])
        # independent: 100000 - 5000 = 95000 settled after buy T+2
        self.assertEqual(led["final_settled_cash"], "95000")
        self.assertEqual(led["accepted"], 1)
        self.assertEqual(led["rejected"], 0)

"""P0 post-freeze verification @ 203717ff+ — suspension enforcement
and membership-integrity adversarial evidence. Synthetic fixtures;
real Agent-10 artifacts env-gated. No production claims."""
import csv
import hashlib
import json
import os
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_correction_impact_level5 import _rec, _staged, ROW  # noqa: E402
from app import backtesting_engine as be  # noqa: E402
from app import correction_impact as ci  # noqa: E402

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
FILLED_SIM = {"status": "filled", "side": "BUY", "symbol": "AAA",
              "entry_date": "2026-01-06", "entry_price": "104",
              "quantity": 10, "fee": "0"}


class TestSuspensionEnforcementVerification(unittest.TestCase):
    """Task 1: suspended securities cannot produce executable
    orders on ANY path; settlement unaffected."""

    def test_forged_filled_sim_during_suspension_rejected(self):
        # bypass attempt: hand-crafted 'filled' sim dated inside the
        # suspension window — ledger bridge must reject it
        bridge = be.orders_from_simulations(
            simulations=[dict(FILLED_SIM)], symbol="AAA",
            order_id_prefix="V", synthetic_zero_fee=True,
            suspensions=SUSP)
        self.assertEqual(bridge["orders"], [])
        self.assertIn("fill_dated_during_suspension",
                      bridge["rejected_events"][0]["reasons"])

    def test_sim_after_resumption_accepted(self):
        sim = dict(FILLED_SIM, entry_date="2026-01-08")
        bridge = be.orders_from_simulations(
            simulations=[sim], symbol="AAA", order_id_prefix="V",
            synthetic_zero_fee=True, suspensions=SUSP)
        self.assertEqual(len(bridge["orders"]), 1)
        self.assertEqual(bridge["orders"][0]["symbol"], "AAA")

    def test_per_sim_symbol_used_over_batch_fallback(self):
        # sim carries its own symbol; batch fallback '*' must not
        # mask a suspension on the real symbol
        sim = dict(FILLED_SIM, symbol="AAA")
        bridge = be.orders_from_simulations(
            simulations=[sim], symbol="*", order_id_prefix="V",
            synthetic_zero_fee=True, suspensions=SUSP)
        self.assertEqual(bridge["orders"], [])

    def test_pending_order_cannot_execute_during_suspension(self):
        # an order whose trade_date falls inside suspension can only
        # arrive via a forged sim — covered above; direct simulate_order
        # path also fails closed
        r = be.simulate_order(
            side="BUY", signal_date="2026-01-05", bars=BARS,
            quantity=10, suspensions=SUSP, symbol="AAA")
        self.assertEqual(r["status"], "unfilled")

    def test_settlement_continues_during_suspension(self):
        # shares bought 01-05 settle T+2 = 01-07 (inside suspension):
        # settlement is a counterparty obligation — cash MUST arrive
        orders = [{"order_id": "B1", "symbol": "AAA", "side": "BUY",
                   "quantity": 10, "price": "100",
                   "trade_date": "2026-01-05", "fee": "0"}]
        led = be.portfolio_ledger(
            initial_capital="5000", orders=orders,
            session_dates=["2026-01-05", "2026-01-06", "2026-01-07",
                           "2026-01-08"],
            settlement_sessions=2,
            mark_prices={"2026-01-07": {"AAA": "107"}})
        # cash 5000-1000=4000 settled; buy locked until 01-07 settle
        self.assertEqual(led["final_settled_cash"], "4000")
        self.assertIn("AAA", led["positions"])


class TestMembershipIntegrityAdversarial(unittest.TestCase):
    """Task 2: every unauthorized membership modification fails closed."""

    def _real_artifacts(self):
        led = os.environ.get("AGENT10_LEDGER_V5")
        excl = os.environ.get("AGENT10_EXCLUDED21")
        if led and excl and Path(led).exists() and Path(excl).exists():
            return led, excl
        return None, None

    def test_modified_proposed_value_breaks_row_hash(self):
        rec = _staged()
        tampered = dict(rec, proposed_value="97")  # hash now stale
        bar = {"symbol": "AAA", "date": "2026-01-05", "open": "100"}
        rep = ci.replay_with_corrections(
            [bar], [tampered],
            staged_key_set={("AAA", "2026-01-05", "open")})
        self.assertEqual(rep["bars_corrected"], 0)
        self.assertEqual(rep["bars"][0]["open"], "100")

    def test_modified_original_value_breaks_row_hash(self):
        rec = _staged()
        tampered = dict(rec, original_value="99")
        bar = {"symbol": "AAA", "date": "2026-01-05", "open": "100"}
        rep = ci.replay_with_corrections(
            [bar], [tampered],
            staged_key_set={("AAA", "2026-01-05", "open")})
        self.assertEqual(rep["bars_corrected"], 0)

    def test_forged_unmarked_record_inside_key_set_rejected(self):
        # replay-time injection: valid-looking record WITHOUT the
        # staged_member marker, key inside the bound set
        forged = _rec(proposed_value="1")  # unmarked
        bar = {"symbol": "AAA", "date": "2026-01-05", "open": "100"}
        rep = ci.replay_with_corrections(
            [bar], [forged],
            staged_key_set={("AAA", "2026-01-05", "open")})
        self.assertEqual(rep["bars_corrected"], 0)
        self.assertEqual(rep["bars"][0]["open"], "100")

    def test_future_dated_forged_staged_member_rejected(self):
        rec = _staged(trade_date="2099-01-01")
        # strip valid hash then restamp for the forged date is NOT
        # possible without the loader — a hand-built staged_member
        # with a wrong/missing hash fails closed
        rec2 = dict(rec)
        rec2["membership_row_sha256"] = "0" * 64
        bar = {"symbol": "AAA", "date": "2099-01-01", "open": "100"}
        rep = ci.replay_with_corrections(
            [bar], [rec2],
            staged_key_set={("AAA", "2099-01-01", "open")})
        self.assertEqual(rep["bars_corrected"], 0)

    def test_removed_row_breaks_staged_count(self):
        led, excl = self._real_artifacts()
        if not led:
            self.skipTest("agent10 artifacts not present")
        rows = open(led, newline="").read().splitlines()
        t = tempfile.NamedTemporaryFile("w", suffix=".csv",
                                        delete=False, newline="")
        t.write("\n".join(rows[:-1]) + "\n")  # drop last data row
        t.close()
        out = ci.load_staged_corrections(t.name,
                                         excluded_keys_path=excl)
        self.assertEqual(out["status"], "BLOCKED")
        self.assertIn("count_mismatch", out["reason"])

    def test_inserted_row_breaks_staged_count(self):
        led, excl = self._real_artifacts()
        if not led:
            self.skipTest("agent10 artifacts not present")
        rows = open(led, newline="").read().splitlines()
        t = tempfile.NamedTemporaryFile("w", suffix=".csv",
                                        delete=False, newline="")
        t.write("\n".join(rows + [rows[-1]]) + "\n")  # duplicate row
        t.close()
        out = ci.load_staged_corrections(t.name,
                                         excluded_keys_path=excl)
        self.assertEqual(out["status"], "BLOCKED")

    def test_modified_value_breaks_membership_digest(self):
        led, excl = self._real_artifacts()
        if not led:
            self.skipTest("agent10 artifacts not present")
        rows = list(csv.DictReader(open(led, newline="")))
        rows[0]["proposed_value"] = "1"
        t = tempfile.NamedTemporaryFile("w", suffix=".csv",
                                        delete=False, newline="")
        w = csv.DictWriter(t, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
        t.close()
        out = ci.load_staged_corrections(t.name,
                                         excluded_keys_path=excl)
        self.assertEqual(out["status"], "BLOCKED")
        self.assertIn("digest_mismatch", out["reason"])


if __name__ == "__main__":
    unittest.main()


class TestSuspensionExitPathVerification(unittest.TestCase):
    """Task 1 (continued): exits cannot execute on suspended
    sessions — stop/target evaluation and time-exit defer to the
    last tradeable bar; fully suspended windows -> pending."""

    def _bars2(self):
        # entry 01-06 open=100; sellable from index+2 (01-08);
        # stop=95 touched on 01-08 AND 01-09
        spec = [("2026-01-05", 100, 100, 96), ("2026-01-06", 100, 100, 96),
                ("2026-01-07", 100, 100, 96), ("2026-01-08", 94, 96, 90),
                ("2026-01-09", 94, 96, 90), ("2026-01-12", 100, 100, 96)]
        out = []
        for i, (d, o, c, lo) in enumerate(spec):
            out.append({"date": d, "open": str(o), "high": "110",
                        "low": str(lo),
                        "close": str(c), "volume": "1000",
                        "evidence_status": "verified",
                        "source_id": "OHLCV", "evidence_id": f"B{i}",
                        "available_at": d + "T16:00:00+05:45"})
        return out

    def _sig(self):
        lvl = {"evidence_status": "verified", "source_id": "LEVEL",
               "evidence_id": "L1",
               "available_at": "2026-01-05T14:00:00+05:45"}
        return {"strategy_id": "trend_momentum", "horizon": "swing",
                "symbol": "AAA", "decision_date": "2026-01-05",
                "decision_time": "2026-01-05T10:00:00+00:00",
                "stop": {"price": "95", **lvl},
                "target": {"price": "130", **lvl},
                "sample_partition": "out_of_sample"}

    def _run(self, susp):
        from app import scanner_backtest as sbt
        return sbt.replay_strategy_horizon(
            strategy_id="trend_momentum", horizon="swing",
            signals=[self._sig()],
            bars_by_symbol={"AAA": self._bars2()},
            partition="out_of_sample",
            round_trip_cost_pct="0.4",
            round_trip_slippage_pct="0.2",
            sellable_after_sessions=2, suspensions=susp)

    def test_stop_exit_deferred_past_suspension(self):
        # 01-08 suspended: stop touched there AND 01-09 -> exit must
        # land on 01-09, never the suspended session
        rep = self._run([{"symbol": "AAA", "start_date": "2026-01-08",
                          "end_date": "2026-01-08"}])
        tr = rep["trades"][0]
        self.assertEqual(tr["exit_date"], "2026-01-09")
        self.assertEqual(tr["exit_reason"], "stop")

    def test_fully_suspended_window_pending_not_stale_exit(self):
        # every post-entry session suspended -> pending, never an
        # exit priced off a stale suspended mark
        rep = self._run([{"symbol": "AAA", "start_date": "2026-01-06",
                          "end_date": "2026-01-12"}])
        self.assertEqual(rep["metrics"]["sample_size"], 0)
        # entry itself is suspended -> rejected at entry gate
        self.assertTrue(any(
            r.get("reason") == "entry_session_suspended"
            for r in rep["rejected_signals"]))

    def test_exit_never_lands_on_suspended_session(self):
        # tail session suspended -> whatever the exit reason, the
        # fill must be on a tradeable bar, never the stale mark
        rep = self._run([{"symbol": "AAA", "start_date": "2026-01-12",
                          "end_date": "2026-01-12"}])
        tr = rep["trades"][0]
        self.assertNotEqual(tr["exit_date"], "2026-01-12")
        self.assertIn(tr["exit_date"],
                      ("2026-01-08", "2026-01-09"))

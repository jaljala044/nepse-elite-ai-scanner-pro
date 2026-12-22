"""Suspension-aware historical replay regression tests."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import scanner_backtest as replay  # noqa: E402
from app.scanner_strategy_lab import STRATEGIES  # noqa: E402


def _bars():
    rows = []
    values = [
        ("2026-01-07", "100", "105", "99", "102"),
        ("2026-01-08", "102", "120", "101", "115"),
        ("2026-01-09", "103", "105", "99", "102"),
    ]
    for day, opn, high, low, close in values:
        rows.append({
            "date": day, "open": opn, "high": high, "low": low,
            "close": close, "volume": "1000",
            "evidence_status": "verified", "source_id": "src-" + day,
            "evidence_id": "ev-" + day,
            "available_at": day + "T16:00:00+05:45",
        })
    return rows


def _signal():
    decision = "2026-01-06T15:00:00+05:45"
    level = lambda name, price: {
        "evidence_status": "verified", "source_id": name,
        "evidence_id": name, "available_at": "2026-01-06T14:00:00+05:45",
        "price": price,
    }
    return {
        "symbol": "AAA", "decision_date": "2026-01-06",
        "decision_time": decision, "strategy_id": next(iter(STRATEGIES)),
        "horizon": "swing", "sample_partition": "out_of_sample",
        "stop": level("stop", "90"), "target": level("target", "110"),
        "signal_id": "signal-1",
    }


class SuspensionReplayTests(unittest.TestCase):
    def run_case(self, suspensions):
        return replay.replay_strategy_horizon(
            strategy_id=next(iter(STRATEGIES)), horizon="swing",
            signals=[_signal()], bars_by_symbol={"AAA": _bars()},
            partition="out_of_sample", round_trip_cost_pct="0",
            round_trip_slippage_pct="0", sellable_after_sessions=0,
            suspensions=suspensions)

    def test_compact_iso_suspension_date_blocks_entry(self):
        result = self.run_case([{"symbol": "AAA", "start_date": "20260107",
                                 "end_date": "20260107"}])
        self.assertEqual(len(result["rejected_signals"]), 1)
        self.assertEqual(result["rejected_signals"][0]["reason"],
                         "entry_session_suspended")

    def test_suspension_blocks_target_and_time_exit_uses_next_open_session(self):
        result = self.run_case([{"symbol": "AAA", "start_date": "2026-01-08",
                                 "end_date": "2026-01-08"}])
        self.assertEqual(result["metrics"]["sample_size"], 1)
        self.assertEqual(result["trades"][0]["exit_date"], "2026-01-09")
        self.assertEqual(result["trades"][0]["exit_reason"], "time_exit_close")

    def test_malformed_or_reversed_suspension_input_is_rejected(self):
        for item in (
            {"symbol": "AAA", "start_date": "bad", "end_date": "2026-01-09"},
            {"symbol": "AAA", "start_date": "2026-01-09",
             "end_date": "2026-01-08"},
        ):
            with self.subTest(item=item):
                with self.assertRaises(ValueError):
                    self.run_case([item])

    def test_suspension_covering_all_exits_leaves_trade_pending(self):
        result = self.run_case([{"symbol": "AAA", "start_date": "2026-01-08",
                                 "end_date": "2026-01-09"}])
        self.assertEqual(result["metrics"]["sample_size"], 0)
        self.assertEqual(result["pending_exits"][0]["reason"],
                         "no_executable_session_after_suspension")


if __name__ == "__main__":
    unittest.main()

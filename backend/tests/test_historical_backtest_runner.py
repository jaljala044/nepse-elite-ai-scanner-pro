"""Real historical backtest runner — consumer -> four-horizon
replay. Synthetic admitted bundle only; BLOCKED_EXTERNAL preserved
for uncertified generations."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_canonical_history_consumer import (  # noqa: E402
    build_bundle, _write_keyring, OHLCV, LEDGER, LEDGER_HEADER,
    _ledger_row)
from app import historical_backtest_runner as hbr  # noqa: E402

CUTOFF = "2026-03-01T00:00:00+00:00"


def _signal(day, horizon):
    lvl = {"evidence_status": "verified", "source_id": "LEVEL",
           "evidence_id": f"LVL-{horizon}",
           "available_at": day + "T14:00:00+05:45"}
    return {"strategy_id": "trend_momentum", "horizon": horizon,
            "symbol": "AAA", "decision_date": day,
            "decision_time": day + "T15:00:00+05:45",
            "sample_partition": "out_of_sample",
            "signal_id": f"SIG-{horizon}",
            "stop": {"price": "90", **lvl},
            "target": {"price": "130", **lvl}}


class TestHistoricalBacktestRunner(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.repo = base / "repo"
        self.ext = base / "keys"
        _write_keyring(self.ext)
        self.kr = self.ext / "operator_keyring.json"

    def tearDown(self):
        self.tmp.cleanup()

    def _bundle(self, *, eligible=6):
        ohlcv = OHLCV + (
            "AAA,1,2026-01-07,109,115,108,114,1300,"
            "2026-01-07T18:00:00+05:45\n"
            "AAA,1,2026-01-08,114,131,113,128,1500,"
            "2026-01-08T18:00:00+05:45\n"
            "AAA,1,2026-01-09,128,132,127,131,1400,"
            "2026-01-09T18:00:00+05:45\n"
            "AAA,1,2026-01-12,131,133,130,132,1100,"
            "2026-01-12T18:00:00+05:45\n")
        ledger = LEDGER + _ledger_row(
            "AAA", "1", "2026-01-07") + _ledger_row(
            "AAA", "1", "2026-01-08") + _ledger_row(
            "AAA", "1", "2026-01-09") + _ledger_row(
            "AAA", "1", "2026-01-12")
        return build_bundle(self.repo, ohlcv=ohlcv, ledger=ledger,
                            eligible=eligible)

    def _signals(self):
        return [_signal("2026-01-05", h)
                for h in ("t_plus_2", "swing", "positional",
                          "investment")]

    def test_blocked_bundle_returns_blocked_external(self):
        bp = self._bundle(eligible=0)
        out = hbr.run_certified_historical_backtest(
            bundle_json=bp, signals=self._signals(),
            decision_cutoff=CUTOFF, keyring_path=self.kr)
        self.assertEqual(out["status"], "BLOCKED_EXTERNAL")
        self.assertIn("no_eligible_records", out["reasons"])
        self.assertFalse(out["production_promotion_allowed"])
        self.assertEqual(out["admitted_records"], 0)

    def test_missing_cutoff_blocked(self):
        bp = self._bundle()
        out = hbr.run_certified_historical_backtest(
            bundle_json=bp, signals=self._signals(),
            decision_cutoff=None, keyring_path=self.kr)
        self.assertEqual(out["status"], "BLOCKED_EXTERNAL")

    def test_missing_signals_blocked(self):
        bp = self._bundle()
        out = hbr.run_certified_historical_backtest(
            bundle_json=bp, signals=[], decision_cutoff=CUTOFF,
            keyring_path=self.kr)
        self.assertEqual(out["status"], "BLOCKED_EXTERNAL")
        self.assertIn("verified_signals_required", out["reasons"])

    def test_admitted_bundle_research_complete(self):
        bp = self._bundle()
        out = hbr.run_certified_historical_backtest(
            bundle_json=bp, signals=self._signals(),
            decision_cutoff=CUTOFF, keyring_path=self.kr)
        self.assertEqual(out["status"], "RESEARCH_COMPLETE")
        self.assertEqual(len(out["horizon_results"]), 4)
        for hr in out["horizon_results"]:
            self.assertEqual(hr["partition"], "out_of_sample")
            self.assertFalse(hr["performance_claimed"])
            self.assertFalse(hr["production_enabled"])
            self.assertEqual(
                hr["bars_source"]["result_label"],
                "HISTORICAL_RESEARCH")
        self.assertFalse(out["production_promotion_allowed"])
        self.assertEqual(out["admitted_records"], 0)


if __name__ == "__main__":
    unittest.main()


class TestRunnerSuspensionPassthrough(unittest.TestCase):
    """Suspension enforcement verified inside the real runner path,
    not just the underlying replay."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.repo = base / "repo"
        self.ext = base / "keys"
        _write_keyring(self.ext)
        self.kr = self.ext / "operator_keyring.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_suspensions_reach_replay(self):
        ohlcv = OHLCV
        bp = build_bundle(self.repo, ohlcv=ohlcv, eligible=2)
        susp = [{"symbol": "AAA",
                 "start_date": "2026-01-06", "end_date": "2026-01-30"}]
        sig = _signal("2026-01-05", "swing")
        out = hbr.run_certified_historical_backtest(
            bundle_json=bp, signals=[sig],
            decision_cutoff=CUTOFF, keyring_path=self.kr,
            suspensions=susp)
        self.assertEqual(out["status"], "RESEARCH_COMPLETE")
        swing = [h for h in out["horizon_results"]
                 if h["horizon"] == "swing"][0]
        self.assertTrue(any(
            r.get("reason") == "entry_session_suspended"
            for r in swing["rejected_signals"]))

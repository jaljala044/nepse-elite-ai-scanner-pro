"""T02 — deterministic four-horizon strategy acceptance.

Synthetic fixtures only; every expected value computed independently
of the functions under test. Verifies that unsuitable signals cannot
become executable trades merely because a numerical score is high —
execution gates are structural/provenance-based, never score-based.
"""
import sys
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.scanner_backtest import (replay_strategy_horizon,
                                  HOLDING_SESSIONS)
from app.scanner_strategy_lab import evaluate_strategy, HORIZONS


def bar(day, o, h, l, c, **kw):
    b = {"date": day, "open": o, "high": h, "low": l, "close": c,
         "volume": kw.get("volume", 100000),
         "evidence_status": "verified", "source_id": "OHLCV",
         "evidence_id": "BAR-" + day,
         "available_at": day + "T16:00:00+05:45"}
    b.update(kw)
    return b


def sessions(start, n):
    """n consecutive weekday dates from start (ISO)."""
    out, d, i = [], date.fromisoformat(start), 0
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def flat_bars(days, base=100):
    return [bar(d, base, base + 2, base - 1, base + 1) for d in days]


def signal(horizon, decision_day, stop="90", target="120",
           strategy="trend_momentum", partition="out_of_sample",
           **extra):
    s = {"strategy_id": strategy, "horizon": horizon, "symbol": "T",
         "decision_date": decision_day,
         "decision_time": decision_day + "T15:00:00+05:45",
         "sample_partition": partition, "signal_id": "SIG-" + horizon,
         "stop": {"price": stop, "evidence_status": "verified",
                  "source_id": "LEVEL", "evidence_id": "STOP-" + horizon,
                  "available_at": decision_day + "T14:00:00+05:45"},
         "target": {"price": target, "evidence_status": "verified",
                    "source_id": "LEVEL", "evidence_id": "TGT-" + horizon,
                    "available_at": decision_day + "T14:00:00+05:45"}}
    s.update(extra)
    return s


def replay(horizon, bars, sig=None, cost="0.4", slip="0.2",
           sellable=2, partition="out_of_sample"):
    return replay_strategy_horizon(
        strategy_id="trend_momentum", horizon=horizon,
        signals=[sig or signal(horizon, bars[0]["date"])],
        bars_by_symbol={"T": bars}, partition=partition,
        round_trip_cost_pct=cost, round_trip_slippage_pct=slip,
        sellable_after_sessions=sellable)


def net_ret(entry, exitp, cost="0.4", slip="0.2"):
    h = (Decimal(cost) + Decimal(slip)) / Decimal("200")
    return float(Decimal(str(exitp)) * (1 - h)
                 / (Decimal(str(entry)) * (1 + h)) - 1) * 100


class TestFourHorizons(unittest.TestCase):
    """Each horizon: verified signal + target hit -> independent math."""

    def test_all_horizons_target_exit(self):
        for hz in ("t_plus_2", "swing", "positional", "investment"):
            days = sessions("2026-01-05", 10)
            bars = flat_bars(days[:1]) + [
                bar(days[1], 100, 125, 99, 120)] + flat_bars(days[2:], 120)
            r = replay(hz, bars)
            self.assertEqual(r["metrics"]["sample_size"], 1, hz)
            t = r["trades"][0]
            self.assertEqual(t["exit_reason"], "target", hz)
            self.assertEqual(t["exit_price"], "120", hz)
            # independent: entry=next open=100, exit=120 target
            self.assertAlmostEqual(
                float(t["net_return_pct"]),
                net_ret(100, 120), places=6, msg=hz)

    def test_horizon_window_bounds_time_exit(self):
        # no target/stop touch -> time_exit_close at entry_i + H - 1
        for hz, h in HOLDING_SESSIONS.items():
            days = sessions("2026-01-05", h + 3)
            bars = flat_bars(days)  # close ~101, never hits 120/90
            r = replay(hz, bars)
            t = r["trades"][0]
            self.assertEqual(t["exit_reason"], "time_exit_close", hz)
            # exit bar index = entry_i(1) + h - 1 -> date days[h]
            self.assertEqual(t["exit_date"], days[h], hz)
            self.assertEqual(t["holding_sessions"], h, hz)

    def test_settlement_lock_gates_stop_exit(self):
        # stop touched during T+2 lock -> exit deferred to sellable
        days = sessions("2026-01-05", 8)
        bars = [bar(days[0], 100, 101, 99, 100),
                bar(days[1], 100, 102, 89, 95),   # stop 90 touched, locked
                bar(days[2], 92, 100, 91, 96),
                bar(days[3], 93, 100, 92, 98),
                bar(days[4], 94, 100, 93, 97)] + flat_bars(days[5:], 97)
        r = replay("t_plus_2", bars, sellable=2)
        t = r["trades"][0]
        self.assertEqual(t["exit_reason"],
                         "stop_exit_after_settlement_lock")
        self.assertEqual(t["exit_date"], days[3])
        self.assertTrue(t["stop_triggered_during_lock"])


class TestUnsuitableSignalsCannotTrade(unittest.TestCase):
    """High numerical score never substitutes for gates."""

    def test_high_score_cannot_override_invalid_structure(self):
        # score=999 field is ignored entirely by execution gates
        days = sessions("2026-01-05", 5)
        bars = flat_bars(days)
        s = signal("swing", days[0], score="999", confidence="0.99")
        s["stop"]["price"] = "105"   # stop >= entry(100) -> invalid
        s["target"]["price"] = "90"  # target <= entry -> invalid
        r = replay("swing", bars, sig=s)
        self.assertEqual(r["metrics"]["sample_size"], 0)
        self.assertEqual(r["metrics"]["rejected_signals"], 1)
        self.assertEqual(r["rejected_signals"][0]["reason"],
                         "long_stop_entry_target_structure_invalid")

    def test_unverified_stop_level_rejected(self):
        days = sessions("2026-01-05", 5)
        s = signal("swing", days[0])
        s["stop"]["evidence_status"] = "unverified"
        r = replay("swing", flat_bars(days), sig=s)
        self.assertEqual(r["metrics"]["rejected_signals"], 1)
        self.assertIn("provenance", r["rejected_signals"][0]["reason"])

    def test_future_level_evidence_rejected(self):
        days = sessions("2026-01-05", 5)
        s = signal("swing", days[0])
        s["target"]["available_at"] = "2026-02-01T00:00:00+05:45"
        r = replay("swing", flat_bars(days), sig=s)
        self.assertEqual(r["metrics"]["rejected_signals"], 1)

    def test_partition_isolation(self):
        # train-partition signal is invisible to out_of_sample replay
        days = sessions("2026-01-05", 5)
        s = signal("swing", days[0], partition="train")
        r = replay("swing", flat_bars(days), sig=s,
                   partition="out_of_sample")
        self.assertEqual(r["metrics"]["sample_size"], 0)
        self.assertEqual(r["metrics"]["rejected_signals"], 0)

    def test_duplicate_signal_identity_rejected(self):
        days = sessions("2026-01-05", 5)
        bars = flat_bars(days)
        s1 = signal("swing", days[0])
        s2 = dict(s1)
        s2["signal_id"] = "SIG-DUP"
        r = replay_strategy_horizon(
            strategy_id="trend_momentum", horizon="swing",
            signals=[s1, s2], bars_by_symbol={"T": bars},
            partition="out_of_sample", round_trip_cost_pct="0.4",
            round_trip_slippage_pct="0.2", sellable_after_sessions=2)
        self.assertEqual(r["metrics"]["rejected_signals"], 1)


class TestStrategyLabGates(unittest.TestCase):
    """evaluate_strategy: missing/unverified evidence -> NO_TRADE even
    when other inputs look strong."""

    def _feat(self, score="80", status="verified", cutoff="2026-01-10T00:00:00+05:45"):
        return {"score": score, "status": status, "source_id": "SRC",
                "evidence_id": "EV", "available_at": "2026-01-09T00:00:00+05:45"}

    def _evidence_all(self, cutoff_features=None):
        feats = {}
        for strat in ("trend_momentum",):
            pass
        # build complete evidence for trend_momentum weights
        names = ["trend", "relative_strength", "wyckoff", "volume",
                 "smc", "liquidity", "sector"]
        return {n: self._feat() for n in names}

    def test_complete_verified_evidence_research_ranked(self):
        ev = self._evidence_all()
        r = evaluate_strategy(strategy_id="trend_momentum", symbol="AAA",
                              horizon="swing", decision_time=
                              "2026-01-10T00:00:00+05:45",
                              history_sessions=45, feature_evidence=ev)
        self.assertEqual(r["status"], "research_ranked")
        self.assertEqual(r["action"], "RESEARCH_ONLY_NO_TRADE")
        self.assertFalse(r["production_enabled"])

    def test_missing_broker_evidence_withheld(self):
        # broker_footprint requires broker_flow+persistence; absent ->
        # coverage fails -> withheld, never tradeable
        ev = {"broker_flow": self._feat(), "broker_persistence":
              self._feat(), "price_confirmation": self._feat(),
              "distribution_risk": self._feat(), "sector": self._feat(),
              "liquidity": self._feat()}
        del ev["broker_persistence"]  # incomplete confirmation
        r = evaluate_strategy(strategy_id="broker_footprint", symbol="AAA",
                              horizon="swing", decision_time=
                              "2026-01-10T00:00:00+05:45",
                              history_sessions=45, feature_evidence=ev)
        self.assertEqual(r["status"], "withheld")
        self.assertEqual(r["action"], "NO_TRADE")
        self.assertIn("broker_persistence", r["missing_features"])

    def test_distribution_warning_blocks_rank(self):
        # distribution_risk unverified -> rejected feature -> withheld
        names = ["broker_flow", "broker_persistence",
                 "price_confirmation", "distribution_risk",
                 "sector", "liquidity"]
        ev = {n: self._feat() for n in names}
        ev["distribution_risk"] = self._feat(status="unverified")
        r = evaluate_strategy(strategy_id="broker_footprint", symbol="AAA",
                              horizon="swing", decision_time=
                              "2026-01-10T00:00:00+05:45",
                              history_sessions=45, feature_evidence=ev)
        self.assertEqual(r["status"], "withheld")
        self.assertIn("distribution_risk", r["rejected_features"])

    def test_ca_restriction_feature_rejected(self):
        names = ["trend", "relative_strength", "wyckoff", "volume",
                 "smc", "liquidity", "sector"]
        ev = {n: self._feat() for n in names}
        ev["sector"] = self._feat(status="restricted")
        r = evaluate_strategy(strategy_id="trend_momentum", symbol="AAA",
                              horizon="positional", decision_time=
                              "2026-01-10T00:00:00+05:45",
                              history_sessions=70, feature_evidence=ev)
        self.assertEqual(r["status"], "withheld")

    def test_future_feature_evidence_rejected(self):
        names = ["trend", "relative_strength", "wyckoff", "volume",
                 "smc", "liquidity", "sector"]
        ev = {n: self._feat() for n in names}
        ev["trend"]["available_at"] = "2026-02-01T00:00:00+05:45"
        r = evaluate_strategy(strategy_id="trend_momentum", symbol="AAA",
                              horizon="swing", decision_time=
                              "2026-01-10T00:00:00+05:45",
                              history_sessions=45, feature_evidence=ev)
        self.assertEqual(r["status"], "withheld")
        self.assertIn("trend", r["rejected_features"])

    def test_insufficient_history_withheld(self):
        names = ["trend", "relative_strength", "wyckoff", "volume",
                 "smc", "liquidity", "sector"]
        ev = {n: self._feat() for n in names}
        # investment horizon needs 120 sessions; give 30
        r = evaluate_strategy(strategy_id="trend_momentum", symbol="AAA",
                              horizon="investment", decision_time=
                              "2026-01-10T00:00:00+05:45",
                              history_sessions=30, feature_evidence=ev)
        self.assertEqual(r["status"], "withheld")
        self.assertFalse(r["history_passed"])

    def test_all_horizons_have_minimum_history(self):
        # independent: HORIZONS min sessions per horizon
        self.assertEqual(HORIZONS["t_plus_2"], 21)
        self.assertEqual(HORIZONS["swing"], 40)
        self.assertEqual(HORIZONS["positional"], 60)
        self.assertEqual(HORIZONS["investment"], 120)


if __name__ == "__main__":
    unittest.main()

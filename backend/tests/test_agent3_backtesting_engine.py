"""P3-agent3 backtesting engine tests — synthetic fixtures only.

All results here are SYNTHETIC and clearly labelled; they validate
mechanics (leakage rejection, cost gating, partition ordering,
portfolio rules, metric math), never real NEPSE performance.
"""
import sys
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import backtesting_engine as be  # noqa: E402
from app import execution_cost_model as ecm  # noqa: E402
from app import performance_analytics as pa  # noqa: E402
from app import scanner_backtest as sb  # noqa: E402


def bar(day, o, h, l, c):
    return {"date": day, "open": o, "high": h, "low": l, "close": c,
            "volume": 10000, "evidence_status": "verified",
            "source_id": "OHLCV", "evidence_id": "BAR-" + day,
            "available_at": day + "T16:00:00+05:45"}


def sig(strategy="trend_momentum", horizon="swing", day="2026-01-01",
        part="out_of_sample"):
    return {"strategy_id": strategy, "horizon": horizon,
            "symbol": "TEST", "decision_date": day,
            "decision_time": day + "T15:00:00+05:45",
            "sample_partition": part, "signal_id": "SIG-" + day,
            "stop": {"price": "90", "evidence_status": "verified",
                     "source_id": "LEVEL", "evidence_id": "STOP-" + day,
                     "available_at": day + "T14:00:00+05:45"},
            "target": {"price": "120", "evidence_status": "verified",
                       "source_id": "LEVEL", "evidence_id": "TGT-" + day,
                       "available_at": day + "T14:00:00+05:45"}}


def bars(n=30, start="2026-01-05"):
    # synthetic uptrend bars, weekdays only for simplicity
    import datetime as dt
    out, d = [], dt.date.fromisoformat(start)
    i = 0
    while len(out) < n:
        if d.weekday() < 5:
            p = 100 + i
            out.append(bar(d.isoformat(), p, p + 2, p - 1, p + 1))
            i += 1
        d += dt.timedelta(days=1)
    return out


class TestLookaheadIsolation(unittest.TestCase):
    def test_future_bar_rejected(self):
        v = be.check_lookahead(
            signal_decision_time="2026-01-01T15:00:00+05:45",
            bar_available_at="2026-01-02T16:00:00+05:45")
        self.assertIn("bar_available_after_decision", v)

    def test_future_corporate_action_rejected(self):
        v = be.check_lookahead(
            signal_decision_time="2026-01-01T15:00:00+05:45",
            bar_available_at="2026-01-01T10:00:00+05:45",
            corporate_action_available_at="2026-01-05T00:00:00+05:45")
        self.assertIn("corporate_action_available_after_decision", v)

    def test_clean_passes(self):
        v = be.check_lookahead(
            signal_decision_time="2026-01-01T15:00:00+05:45",
            bar_available_at="2026-01-01T10:00:00+05:45",
            fundamentals_available_at="2025-12-31T00:00:00+05:45")
        self.assertEqual(v, [])

    def test_invalid_decision_time(self):
        v = be.check_lookahead(signal_decision_time="not-a-time",
                               bar_available_at="2026-01-01T10:00:00+05:45")
        self.assertEqual(v, ["decision_time_invalid"])


class TestCostModel(unittest.TestCase):
    def test_unverified_components_incomplete(self):
        s = ecm.cost_schedule_for("2024-06-01", notional="100000",
                                  quantity="100")
        self.assertEqual(s["status"], "incomplete")
        self.assertIn("slippage", s["unresolved_components"])
        self.assertIsNone(ecm.estimate_round_trip_cost_pct(s))

    def test_verified_overrides_complete(self):
        ev = {"slippage_pct": {"value": "0.005",
                               "evidence_status": "verified",
                               "source_id": "SRC", "evidence_id": "E1",
                               "available_at": "2024-01-01T00:00:00+05:45"},
              "regulatory_fee_pct": {"value": "0.001",
                                     "evidence_status": "verified",
                                     "source_id": "SRC",
                                     "evidence_id": "E2",
                                     "available_at": "2024-01-01T00:00:00+05:45"},
              "participation_cap_pct": {"value": "0.10",
                                        "evidence_status": "verified",
                                        "source_id": "SRC",
                                        "evidence_id": "E3",
                                        "available_at": "2024-01-01T00:00:00+05:45"},
              "circuit_band_pct": {"value": "0.10",
                                   "evidence_status": "verified",
                                   "source_id": "SRC",
                                   "evidence_id": "E4",
                                   "available_at": "2024-01-01T00:00:00+05:45"}}
        s = ecm.cost_schedule_for("2024-06-01", notional="100000",
                                  quantity="100", evidence=ev)
        self.assertEqual(s["status"], "complete")
        pct = ecm.estimate_round_trip_cost_pct(s)
        self.assertIsNotNone(pct)
        self.assertGreater(pct, 0)

    def test_unverified_override_ignored(self):
        ev = {"slippage_pct": {"value": "0.005",
                               "evidence_status": "unverified",
                               "source_id": "SRC", "evidence_id": "E1",
                               "available_at": "2024-01-01T00:00:00+05:45"}}
        s = ecm.cost_schedule_for("2024-06-01", notional="100000",
                                  quantity="100", evidence=ev)
        self.assertIn("slippage", s["unresolved_components"])


class TestWalkForward(unittest.TestCase):
    def test_chronological_no_overlap(self):
        dates = [f"2024-{m:02d}-{d:02d}" for m in range(1, 13)
                 for d in range(1, 29)]
        folds = be.walk_forward_partitions(dates, n_folds=2,
                                           min_train=100, min_val=30,
                                           min_oos=30)
        self.assertTrue(folds)
        for f in folds:
            self.assertTrue(all(f["train"][i] <= f["train"][i + 1]
                                for i in range(len(f["train"]) - 1)))
            self.assertLess(max(f["train"]), min(f["validation"]))
            self.assertLess(max(f["validation"]), min(f["out_of_sample"]))

    def test_insufficient_history_empty(self):
        self.assertEqual(be.walk_forward_partitions(
            ["2024-01-01", "2024-01-02"]), [])


class TestPortfolioRisk(unittest.TestCase):
    def test_caps_and_blocked(self):
        flat = [bar(r["date"], 100, 102, 99, 101) for r in bars(10)]
        bs = {s: flat for s in ("AAA", "BBB", "CCC", "DDD", "EEE")}
        sigs = [{"symbol": s, "decision_date": d}
                for s, d in zip(("AAA", "BBB", "CCC", "DDD", "EEE"),
                                ("2026-01-05", "2026-01-06", "2026-01-07",
                                 "2026-01-08", "2026-01-09"))]
        r = be.portfolio_risk_simulate(
            signals=sigs, bars_by_symbol=bs, capital="100000",
            max_position_pct=Decimal("10"), max_sector_pct=Decimal("30"),
            max_concurrent=5, sector_of=lambda s: "same")
        # 3 x 10% positions fill the 30% sector cap; 4th/5th blocked
        self.assertEqual(len(r["trades"]), 3)
        self.assertEqual(sum(1 for b in r["blocked_signals"]
                             if b["reason"] == "sector_concentration_cap"),
                         2)

    def test_concurrent_cap(self):
        bs = {s: bars(30) for s in ("AAA", "BBB", "CCC")}
        sigs = [{"symbol": s, "decision_date": d}
                for s, d in zip(("AAA", "BBB", "CCC"),
                                ("2026-01-05", "2026-01-06", "2026-01-07"))]
        r = be.portfolio_risk_simulate(
            signals=sigs, bars_by_symbol=bs, capital="100000",
            max_position_pct=Decimal("10"), max_sector_pct=Decimal("90"),
            max_concurrent=1, sector_of=lambda s: "s" + s)
        self.assertEqual(len(r["trades"]), 1)
        self.assertTrue(any(b["reason"] == "max_concurrent_positions"
                            for b in r["blocked_signals"]))

    def test_cash_buffer_preserved(self):
        bs = {"AAA": bars(10)}
        r = be.portfolio_risk_simulate(
            signals=[{"symbol": "AAA", "decision_date": "2026-01-05"}],
            bars_by_symbol=bs, capital="100000",
            cash_buffer_pct=Decimal("50"))
        self.assertGreaterEqual(Decimal(r["final_cash"]),
                                Decimal("50000"))


class TestAnalytics(unittest.TestCase):
    def test_metrics_math(self):
        trades = [{"net_return_pct": "10", "exit_reason": "target"},
                  {"net_return_pct": "-5", "exit_reason": "stop"},
                  {"net_return_pct": "10", "exit_reason": "target"},
                  {"net_return_pct": "-5", "exit_reason": "stop"}] * 10
        m = pa.evaluate_trades(trades, minimum_sample=5)
        self.assertEqual(m["sample_size"], 40)
        self.assertFalse(m["insufficient_sample"])
        self.assertAlmostEqual(m["win_rate_pct"], 50.0, places=1)
        self.assertAlmostEqual(m["profit_factor"], 2.0, places=3)

    def test_insufficient_sample_flagged(self):
        m = pa.evaluate_trades([{"net_return_pct": "5"}],
                               minimum_sample=30)
        self.assertTrue(m["insufficient_sample"])

    def test_empty_trade_list(self):
        m = pa.evaluate_trades([], minimum_sample=1)
        self.assertEqual(m["sample_size"], 0)
        self.assertIsNone(m["win_rate_pct"])


class TestReplayAdversarial(unittest.TestCase):
    def test_duplicate_signal_rejected(self):
        s = sig()
        res = sb.replay_strategy_horizon(
            strategy_id="trend_momentum", horizon="swing",
            signals=[s, dict(s)], bars_by_symbol={"TEST": bars()},
            partition="out_of_sample", round_trip_cost_pct=Decimal("0"),
            round_trip_slippage_pct=Decimal("0"))
        self.assertEqual(len(res["trades"]), 1)
        self.assertTrue(res["rejected_signals"])

    def test_missing_bars_rejected(self):
        res = sb.replay_strategy_horizon(
            strategy_id="trend_momentum", horizon="swing",
            signals=[sig()], bars_by_symbol={},
            partition="out_of_sample", round_trip_cost_pct=Decimal("0"),
            round_trip_slippage_pct=Decimal("0"))
        self.assertEqual(len(res["trades"]), 0)
        self.assertTrue(res["rejected_signals"])

    def test_synthetic_labelled(self):
        # all fixtures above are synthetic; engine marks zero-cost runs
        res = be.run_strategy_horizons(
            strategy_id="trend_momentum", signals=[sig()],
            bars_by_symbol={"TEST": bars()}, partitions=["out_of_sample"])
        for hr in res["horizon_results"]:
            self.assertEqual(hr["cost_basis"], "zero_cost_research_only")


class TestSignalOutcome(unittest.TestCase):
    def test_early_late_classification(self):
        early = be.classify_signal_outcome(
            signal_date="2026-01-01", entry_date="2026-01-02",
            exit_date="2026-01-05", horizon_sessions=20)
        self.assertEqual(early["timing"], "early_exit")
        late = be.classify_signal_outcome(
            signal_date="2026-01-01", entry_date="2026-01-02",
            exit_date="2026-06-01", horizon_sessions=20)
        self.assertEqual(late["timing"], "late_exit")
        self.assertEqual(late["classification"], "outcome_recorded")

    def test_entry_before_signal_flagged(self):
        r = be.classify_signal_outcome(
            signal_date="2026-01-05", entry_date="2026-01-01",
            exit_date="2026-01-10", horizon_sessions=5)
        self.assertEqual(r["classification"], "entry_before_signal")


if __name__ == "__main__":
    unittest.main()

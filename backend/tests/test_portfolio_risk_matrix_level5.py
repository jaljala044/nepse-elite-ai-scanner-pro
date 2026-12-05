"""Level-5 T09 — portfolio risk acceptance matrix.

Explicit coverage of every required control. New limits
(max_risk_per_trade_pct, max_aggregate_open_risk_pct,
max_horizon_exposure_pct, max_correlation_group_pct) are PROPOSED
RESEARCH CONFIGURATION — not approved production policy.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.portfolio_simulation import PortfolioConfig, PortfolioSim  # noqa: E402


def _sim(**kw):
    cfg = PortfolioConfig(initial_cash=100_000.0,
                          settlement_lag_days=2, **kw)
    return PortfolioSim(config=cfg, cash=cfg.initial_cash)


class TestPortfolioRiskMatrix(unittest.TestCase):

    # --- already-covered controls (regression anchors) -------------
    def test_concurrent_position_limit(self):
        sim = _sim(max_concurrent_positions=2)
        self.assertTrue(sim.open_position("A", "SEC", 10, 100,
                                          "2026-01-05"))
        self.assertTrue(sim.open_position("B", "SEC", 10, 100,
                                          "2026-01-05"))
        self.assertTrue(sim.open_position("C", "SEC", 10, 100,
                                          "2026-01-05"))
        self.assertTrue(any(v["type"] == "MAX_CONCURRENT_POSITIONS"
                            for v in sim.violations))

    def test_settlement_aware_cash(self):
        sim = _sim()
        sim.open_position("A", "SEC", 100, 500, "2026-01-05")
        sim.close_position("A", 550, "2026-01-06")
        # proceeds pending T+2 — cannot fund a new position;
        # remaining settled cash is exactly 50000, so a 60000
        # order must fail even though 55000 is pending
        self.assertEqual(sim.cash, 50_000.0)
        ok = sim.open_position("B", "SEC", 120, 500, "2026-01-07")
        self.assertFalse(ok)
        self.assertTrue(any(v["type"] == "INSUFFICIENT_CASH"
                            for v in sim.violations))
        sim.step_day(); sim.step_day()
        self.assertEqual(sim.cash, 105_000.0)

    def test_sector_and_position_limits(self):
        # legacy config fields are FRACTIONS (0.10 = 10%)
        sim = _sim(max_position_pct=0.10, max_sector_pct=0.30,
                   max_gross_exposure_pct=0.90)
        sim.open_position("A", "BANK", 150, 100, "2026-01-05")
        self.assertTrue(any(v["type"] == "MAX_POSITION_PCT"
                            for v in sim.violations))

    # --- T09 new controls ------------------------------------------
    def test_risk_per_trade_cap(self):
        # PROPOSED: max 2% equity risk per trade
        sim = _sim(max_risk_per_trade_pct=2.0)
        # 100 sh, entry 100, stop 90 -> risk 1000 = 1% of 100k -> ok
        self.assertTrue(sim.open_position("A", "SEC", 100, 100,
                                          "2026-01-05",
                                          stop_price=90))
        # 300 sh -> risk 3000 = 3% -> rejected BEFORE opening
        self.assertFalse(sim.open_position("B", "SEC", 300, 100,
                                           "2026-01-05",
                                           stop_price=90))
        self.assertTrue(any(v["type"] == "RISK_PER_TRADE_EXCEEDED"
                            for v in sim.violations))
        self.assertNotIn("B", sim.positions)

    def test_invalid_stop_rejected(self):
        sim = _sim()
        self.assertFalse(sim.open_position("A", "SEC", 10, 100,
                                           "2026-01-05",
                                           stop_price=105))
        self.assertFalse(sim.open_position("B", "SEC", 10, 100,
                                           "2026-01-05",
                                           stop_price=0))

    def test_aggregate_open_risk_cap(self):
        # PROPOSED: aggregate open risk <= 5% equity
        sim = _sim(max_aggregate_open_risk_pct=5.0)
        # each: 100 sh risk 10 -> 1000 = 1%
        for i in range(4):
            self.assertTrue(sim.open_position(
                f"S{i}", "SEC", 100, 100, "2026-01-05",
                stop_price=90))
        # 5th would push aggregate to 5000 = 5% -> boundary allowed?
        # proj = 4000+1000 = 5000 == 5% of 100k -> allowed (<=)
        self.assertTrue(sim.open_position("S4", "SEC", 100, 100,
                                          "2026-01-05",
                                          stop_price=90))
        # 6th -> 6000 > 5000 -> rejected
        self.assertFalse(sim.open_position("S5", "SEC", 100, 100,
                                           "2026-01-05",
                                           stop_price=90))
        self.assertTrue(any(v["type"] ==
                            "AGGREGATE_OPEN_RISK_EXCEEDED"
                            for v in sim.violations))
        self.assertEqual(sim.report()["aggregate_open_risk"], 5000.0)

    def test_horizon_exposure_allocation(self):
        # PROPOSED: no single horizon may exceed 40% equity —
        # prevents one strategy family consuming all capital
        sim = _sim(max_horizon_exposure_pct=40.0)
        self.assertTrue(sim.open_position("A", "SEC", 30, 100,
                                          "2026-01-05",
                                          horizon="swing"))   # 3000
        self.assertTrue(sim.open_position("B", "SEC", 30, 100,
                                          "2026-01-05",
                                          horizon="swing"))   # 6000
        # third swing position 3900 -> 9900 = 9.9% ok; push past 40k
        self.assertTrue(sim.open_position("C", "SEC", 300, 100,
                                          "2026-01-05",
                                          horizon="swing"))  # 36000
        self.assertFalse(sim.open_position("D", "SEC", 50, 100,
                                           "2026-01-05",
                                           horizon="swing"))  # +5000
        self.assertTrue(any(v["type"] == "HORIZON_EXPOSURE_EXCEEDED"
                            and v["horizon"] == "swing"
                            for v in sim.violations))
        # a DIFFERENT horizon still has headroom
        self.assertTrue(sim.open_position("E", "SEC", 50, 100,
                                          "2026-01-05",
                                          horizon="t_plus_2"))
        rep = sim.report()
        self.assertIn("swing", rep["horizon_exposure"])
        self.assertIn("t_plus_2", rep["horizon_exposure"])

    def test_correlation_group_limit(self):
        # PROPOSED: correlated group capped at 25% equity
        sim = _sim(max_correlation_group_pct=25.0)
        self.assertTrue(sim.open_position("A", "SEC1", 20, 100,
                                          "2026-01-05",
                                          correlation_group="banks"))
        self.assertTrue(sim.open_position("B", "SEC2", 20, 100,
                                          "2026-01-05",
                                          correlation_group="banks"))
        # 4000+4000=8000; +3000 -> 11000 ok; +2000 -> 13000 ok;
        # push beyond 25000
        self.assertTrue(sim.open_position("C", "SEC3", 30, 100,
                                          "2026-01-05",
                                          correlation_group="banks"))
        self.assertTrue(sim.open_position("D", "SEC4", 20, 100,
                                          "2026-01-05",
                                          correlation_group="banks"))
        # exposure now 9000; +17000 -> 26000 > 25000 rejected
        self.assertFalse(sim.open_position("E", "SEC5", 170, 100,
                                           "2026-01-05",
                                           correlation_group="banks"))
        self.assertTrue(any(v["type"] ==
                            "CORRELATION_GROUP_EXCEEDED"
                            for v in sim.violations))
        # different group unaffected
        self.assertTrue(sim.open_position("F", "SEC6", 170, 100,
                                          "2026-01-05",
                                          correlation_group="tech"))

    def test_same_capital_cannot_double_fund(self):
        # unsettled buy cost already deducted; a second buy can only
        # use REMAINING settled cash — overlapping horizons share the
        # same pool, never duplicate it
        sim = _sim()
        self.assertTrue(sim.open_position("A", "SEC", 500, 100,
                                          "2026-01-05",
                                          horizon="investment"))
        # cash now 50000; swing position limited to remaining cash
        self.assertTrue(sim.open_position("B", "SEC", 400, 100,
                                          "2026-01-05",
                                          horizon="swing"))
        self.assertFalse(sim.open_position("C", "SEC", 200, 100,
                                           "2026-01-05",
                                           horizon="positional"))
        self.assertEqual(sim.cash, 10000.0)
        self.assertEqual(len([p for p in sim.positions.values()
                              if p.status == "OPEN"]), 2)


if __name__ == "__main__":
    unittest.main()


class TestAggregateRiskFailClosedLevel5F02(unittest.TestCase):
    """F02 — aggregate open risk cannot be bypassed by missing or
    manipulated stops; negative computed risk never offsets."""

    def test_missing_stop_blocks_capped_opens(self):
        # PROPOSED aggregate cap 5%: an existing position WITHOUT a
        # stop makes aggregate risk unverifiable -> all further
        # stop-carrying opens rejected too (fail closed)
        # open the unstopped position BEFORE the cap is configured
        sim = _sim()
        sim.open_position("U", "SEC", 10, 100, "2026-01-05")
        sim.config.max_aggregate_open_risk_pct = 5.0  # cap engaged
        ok = sim.open_position("V", "SEC", 10, 100, "2026-01-05",
                               stop_price=90)
        self.assertFalse(ok)
        self.assertTrue(any(v["type"] ==
                            "AGGREGATE_OPEN_RISK_UNVERIFIABLE"
                            for v in sim.violations))

    def test_new_position_without_stop_rejected_under_cap(self):
        sim = _sim(max_aggregate_open_risk_pct=5.0)
        self.assertTrue(sim.open_position("A", "SEC", 10, 100,
                                          "2026-01-05",
                                          stop_price=90))
        # second position has NO stop -> unverifiable -> rejected
        self.assertFalse(sim.open_position("B", "SEC", 10, 100,
                                           "2026-01-05"))
        self.assertTrue(any(v.get("reason") ==
                            "new_position_missing_stop"
                            for v in sim.violations))

    def test_negative_risk_never_offsets(self):
        # _open_risk only counts entry>stop positions; a hypothetical
        # negative contribution cannot reduce the aggregate — verify
        # two normal positions sum correctly and a third oversized
        # one is rejected on the SUM, not netted
        sim = _sim(max_aggregate_open_risk_pct=5.0)
        # each risk = 100*(100-90)=1000; cap=5000 -> 5 positions max
        for i in range(5):
            self.assertTrue(sim.open_position(
                f"P{i}", "SEC", 100, 100, "2026-01-05",
                stop_price=90))
        self.assertEqual(sim.report()["aggregate_open_risk"], 5000.0)
        self.assertFalse(sim.open_position("PX", "SEC", 100, 100,
                                           "2026-01-05",
                                           stop_price=90))
        # and _open_risk never goes negative even if data weird:
        # only OPEN positions with entry>stop contribute
        self.assertGreaterEqual(sim._open_risk(), 0)

    def test_stop_above_entry_rejected(self):
        sim = _sim(max_aggregate_open_risk_pct=5.0)
        self.assertFalse(sim.open_position("A", "SEC", 10, 100,
                                           "2026-01-05",
                                           stop_price=110))
        self.assertTrue(any(v["type"] == "INVALID_STOP"
                            for v in sim.violations))

    def test_trailing_stop_update_recomputes(self):
        # trailing stop = caller updates stop_price; risk recomputes
        sim = _sim(max_aggregate_open_risk_pct=5.0)
        sim.open_position("A", "SEC", 100, 100, "2026-01-05",
                          stop_price=90)
        self.assertEqual(sim.report()["aggregate_open_risk"], 1000.0)
        sim.positions["A"].stop_price = 95  # trail up
        self.assertEqual(sim.report()["aggregate_open_risk"], 500.0)

    def test_partial_execution_risk_scales(self):
        # partial fill: fewer shares -> proportionally less risk;
        # cap check uses ACTUAL filled quantity
        sim = _sim(max_aggregate_open_risk_pct=5.0)
        # full 100sh risk=1000 ok; a "partial" 60sh risk=600 also ok
        self.assertTrue(sim.open_position("A", "SEC", 60, 100,
                                          "2026-01-05",
                                          stop_price=90))
        self.assertEqual(sim.report()["aggregate_open_risk"], 600.0)

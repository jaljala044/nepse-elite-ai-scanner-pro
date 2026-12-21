import unittest

from app.portfolio_simulation import PortfolioConfig, PortfolioSim


class PortfolioSimulationRiskGuardTests(unittest.TestCase):
    def test_closed_settled_position_is_not_counted_in_equity_twice(self):
        config = PortfolioConfig(
            initial_cash=100000,
            settlement_lag_days=2,
            max_risk_per_trade_pct=2.0,
        )
        sim = PortfolioSim(config=config, cash=100000)
        self.assertTrue(sim.open_position(
            "AAA", "Bank", 100, 100, "2026-12-01", stop_price=90))
        self.assertEqual(sim.close_position("AAA", 100, "2026-12-02"), 0)
        sim.step_day()
        sim.step_day()
        self.assertEqual(sim.cash, 100000)
        self.assertEqual(sim._equity(), 100000)
        self.assertFalse(sim.open_position(
            "BBB", "Bank", 210, 100, "2026-12-03", stop_price=90))
        self.assertEqual(sim.violations[-1]["type"], "RISK_PER_TRADE_EXCEEDED")

    def test_missing_stop_is_rejected_when_per_trade_risk_cap_is_enabled(self):
        config = PortfolioConfig(
            initial_cash=100000,
            max_risk_per_trade_pct=2.0,
            max_aggregate_open_risk_pct=None,
        )
        sim = PortfolioSim(config=config, cash=100000)
        self.assertFalse(sim.open_position(
            "AAA", "Bank", 300, 100, "2026-12-01"))
        self.assertEqual(sim.violations[-1]["type"], "OPEN_RISK_UNVERIFIABLE")


if __name__ == "__main__":
    unittest.main()

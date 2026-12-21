import unittest
from datetime import date, timedelta
from app.portfolio_backtest import run_portfolio_backtest


class PortfolioBacktestTests(unittest.TestCase):
    def setUp(self):
        self.days = [(date(2025, 1, 1) + timedelta(days=i)).isoformat() for i in range(10)]
        self.rows = {"AAA": [
            {"date": day, "open": 100, "high": 110, "low": 95,
             "close": close, "volume": 10000}
            for day, close in zip(self.days, [100, 100, 105, 110, 110, 110, 110, 110, 110, 110])
        ]}
        self.signal = {
            "classification": "research_only_not_execution", "symbol": "AAA",
            "decision_time": self.days[0] + "T15:00:00+05:45",
            "action": "BUY", "horizon": "t_plus_2",
            "details": {"decision_date": self.days[0],
                        "plan": {"entry": "100", "stop": "90", "targets": ["110"]}}
        }

    def runner(self, **kwargs):
        qty = kwargs["quantity"]
        return {
            "status": "scenario_completed", "entry_session": self.days[1],
            "exit_session": self.days[3], "scenario_quantity": min(qty, 1000),
            "buy_scenario_price": "100", "sell_scenario_price": "110",
            "buy_cash": float(min(qty, 1000) * 100),
            "sell_cash": float(min(qty, 1000) * 110),
            "net_pnl": float(min(qty, 1000) * 10),
            "net_return_pct": 10.0,
        }

    def run_portfolio(self, **overrides):
        args = dict(
            signals=[self.signal], rows_by_symbol=self.rows,
            verified_sessions_by_symbol={"AAA": self.days},
            evaluation_date=self.days[-1], portfolio_sessions=self.days,
            sector_by_symbol={"AAA": "Hydropower"},
            initial_capital=10000, max_positions=3,
            max_position_pct=0.20, max_sector_pct=0.40,
            risk_per_trade_pct=0.01,
            cost_assumptions_by_symbol={"AAA": {}},
            execution_config_by_symbol={"AAA": {}},
            scenario_runner=self.runner,
        )
        args.update(overrides)
        return run_portfolio_backtest(**args)

    def test_cash_risk_sizing_and_daily_equity_curve(self):
        result = self.run_portfolio()
        self.assertEqual(result["trade_count"], 1)
        self.assertEqual(result["trades"][0]["quantity"], 10)
        self.assertEqual(result["initial_capital"], 10000)
        self.assertAlmostEqual(result["ending_equity"], 10100)
        self.assertAlmostEqual(result["net_return_pct"], 1.0)
        self.assertEqual(len(result["equity_curve"]), 10)
        self.assertEqual(result["trades"][0]["cash_settlement_date"], self.days[5])
        self.assertEqual(result["cash_settlement"]["unsettled_receivable_count"], 0)
        self.assertEqual(result["classification"],
                         "portfolio_level_hypothetical_execution_scenario_not_exchange_fills")

    def test_missing_sized_buy_price_is_not_replaced_by_probe_price(self):
        calls = 0
        def missing_buy_price(**kwargs):
            nonlocal calls
            calls += 1
            result = self.runner(**kwargs)
            if calls > 1:
                result.pop("buy_scenario_price")
                result["buy_cash"] = result["scenario_quantity"] * 105
            return result

        portfolio = self.run_portfolio(scenario_runner=missing_buy_price)
        self.assertIsNone(portfolio["trades"][0]["entry_price"])
        calls = 0

        inputs = dict(
            signals=[self.signal], rows_by_symbol=self.rows,
            verified_sessions_by_symbol={"AAA": self.days},
            evaluation_date=self.days[-1], portfolio_sessions=self.days,
            sector_by_symbol={"AAA": "Hydropower"},
            initial_capital=10000, max_positions=3,
            max_position_pct=0.20, max_sector_pct=0.40,
            risk_per_trade_pct=0.01,
            cost_assumptions_by_symbol={"AAA": {}},
            execution_config_by_symbol={"AAA": {}},
            scenario_runner=missing_buy_price,
        )
        from app.portfolio_backtest import reconcile_signal_portfolio
        with self.assertRaisesRegex(ValueError, "execution_scenario_price_missing"):
            reconcile_signal_portfolio(
                portfolio_inputs=inputs,
                evidence_cutoff=self.days[-1] + "T18:00:00+05:45")

    def test_sector_cap_prevents_second_same_sector_position(self):
        second = dict(self.signal, symbol="BBB")
        rows = dict(self.rows, BBB=[dict(x) for x in self.rows["AAA"]])
        result = self.run_portfolio(
            signals=[self.signal, second], rows_by_symbol=rows,
            verified_sessions_by_symbol={"AAA": self.days, "BBB": self.days},
            sector_by_symbol={"AAA": "Hydropower", "BBB": "Hydropower"},
            cost_assumptions_by_symbol={"AAA": {}, "BBB": {}},
            execution_config_by_symbol={"AAA": {}, "BBB": {}},
            max_sector_pct=0.10,
        )
        self.assertEqual(result["trade_count"], 1)
        self.assertTrue(any(x["reason"] == "capital_sector_or_risk_limit"
                            for x in result["withheld"]))


    def test_sale_proceeds_are_not_spendable_before_t_plus_2_settlement(self):
        second = dict(self.signal, symbol="BBB", decision_time=self.days[2] + "T15:00:00+05:45")
        rows = dict(self.rows, BBB=[dict(x) for x in self.rows["AAA"]])

        def delayed_runner(**kwargs):
            symbol = kwargs["signal"]["symbol"]
            qty = min(kwargs["quantity"], 1000)
            entry_day = self.days[1] if symbol == "AAA" else self.days[6]
            exit_day = self.days[3] if symbol == "AAA" else self.days[7]
            return {
                "status": "scenario_completed", "entry_session": entry_day,
                "exit_session": exit_day, "scenario_quantity": qty,
                "buy_scenario_price": "100", "sell_scenario_price": "100",
                "buy_cash": float(qty * 100), "sell_cash": float(qty * 100),
                "net_pnl": 0.0, "net_return_pct": 0.0,
            }

        result = self.run_portfolio(
            signals=[self.signal, second], rows_by_symbol=rows,
            verified_sessions_by_symbol={"AAA": self.days, "BBB": self.days},
            sector_by_symbol={"AAA": "Hydropower", "BBB": "Banking"},
            cost_assumptions_by_symbol={"AAA": {}, "BBB": {}},
            execution_config_by_symbol={"AAA": {}, "BBB": {}},
            initial_capital=1000, max_position_pct=1.0, max_sector_pct=1.0,
            risk_per_trade_pct=0.10, scenario_runner=delayed_runner,
        )
        self.assertEqual(result["trade_count"], 2)
        self.assertEqual(result["trades"][0]["cash_settlement_date"], self.days[5])
        self.assertEqual(result["trades"][1]["entry_date"], self.days[6])

    def test_drawdown_breaker_blocks_later_entries(self):
        second = dict(self.signal, symbol="BBB", decision_time=self.days[2] + "T15:00:00+05:45")
        rows = dict(self.rows, BBB=[dict(x) for x in self.rows["AAA"]])

        def loss_then_later(**kwargs):
            symbol = kwargs["signal"]["symbol"]
            qty = min(kwargs["quantity"], 1000)
            return {
                "status": "scenario_completed",
                "entry_session": self.days[1] if symbol == "AAA" else self.days[4],
                "exit_session": self.days[3] if symbol == "AAA" else self.days[5],
                "scenario_quantity": qty, "buy_scenario_price": "100",
                "sell_scenario_price": "80" if symbol == "AAA" else "110",
                "buy_cash": float(qty * 100), "sell_cash": float(qty * (80 if symbol == "AAA" else 110)),
                "net_pnl": float(qty * (-20 if symbol == "AAA" else 10)),
                "net_return_pct": -20.0 if symbol == "AAA" else 10.0,
            }

        result = self.run_portfolio(
            signals=[self.signal, second], rows_by_symbol=rows,
            verified_sessions_by_symbol={"AAA": self.days, "BBB": self.days},
            sector_by_symbol={"AAA": "Hydropower", "BBB": "Banking"},
            cost_assumptions_by_symbol={"AAA": {}, "BBB": {}},
            execution_config_by_symbol={"AAA": {}, "BBB": {}},
            max_drawdown_pct=0.01, scenario_runner=loss_then_later,
        )
        self.assertTrue(result["circuit_breaker_triggered"])
        self.assertTrue(any(x["reason"] == "portfolio_drawdown_circuit_breaker_active"
                            for x in result["withheld"]))

    def test_missing_sized_entry_price_is_not_replaced_by_probe_price(self):
        def missing_sized_price(**kwargs):
            result=self.runner(**kwargs)
            if kwargs["quantity"] != 1_000_000_000:
                result.pop("buy_scenario_price",None)
            return result
        result=self.run_portfolio(scenario_runner=missing_sized_price)
        self.assertIsNone(result["trades"][0]["entry_price"])

    def test_reconciliation_rejects_missing_sized_entry_price(self):
        from app.portfolio_backtest import reconcile_signal_portfolio
        def missing_sized_price(**kwargs):
            result=self.runner(**kwargs)
            if kwargs["quantity"] != 1_000_000_000:
                result.pop("buy_scenario_price",None)
            return result
        inputs=dict(signals=[self.signal],rows_by_symbol=self.rows,
                    verified_sessions_by_symbol={"AAA":self.days},
                    evaluation_date=self.days[-1],portfolio_sessions=self.days,
                    sector_by_symbol={"AAA":"Hydropower"},initial_capital=10000,
                    max_positions=3,max_position_pct=.2,max_sector_pct=.4,
                    risk_per_trade_pct=.01,cost_assumptions_by_symbol={"AAA":{}},
                    execution_config_by_symbol={"AAA":{}},scenario_runner=missing_sized_price)
        with self.assertRaisesRegex(ValueError,"execution_scenario_price_missing"):
            reconcile_signal_portfolio(portfolio_inputs=inputs,
                                       evidence_cutoff="2025-01-11T00:00:00+00:00")

    def test_duplicate_portfolio_sessions_rejected(self):
        with self.assertRaisesRegex(ValueError, "sorted_unique"):
            self.run_portfolio(portfolio_sessions=[self.days[0], self.days[0], self.days[-1]])

    def test_risk_budget_cannot_exceed_position_cap(self):
        with self.assertRaisesRegex(ValueError, "risk_budget_cannot_exceed_position_cap"):
            self.run_portfolio(risk_per_trade_pct=0.5)


    def test_nonempty_signal_ledger_reconciliation(self):
        from app.portfolio_backtest import reconcile_signal_portfolio
        def fee_runner(**kwargs):
            result = self.runner(**kwargs)
            result["buy_cash"] += 2
            result["sell_cash"] -= 3
            result["net_pnl"] -= 5
            return result
        inputs = dict(signals=[self.signal, dict(self.signal, symbol="BBB")],
                      rows_by_symbol=dict(self.rows, BBB=self.rows["AAA"]),
                      verified_sessions_by_symbol={"AAA":self.days,"BBB":self.days},
                      evaluation_date=self.days[-1], portfolio_sessions=self.days,
                      sector_by_symbol={"AAA":"Hydropower","BBB":"Banking"},
                      initial_capital=10000, max_positions=3, max_position_pct=0.2,
                      max_sector_pct=0.4, risk_per_trade_pct=0.01,
                      cost_assumptions_by_symbol={"AAA":{},"BBB":{}},
                      execution_config_by_symbol={"AAA":{},"BBB":{}},
                      scenario_runner=fee_runner)
        result = reconcile_signal_portfolio(portfolio_inputs=inputs,
            evidence_cutoff="2025-01-11T00:00:00+00:00")
        self.assertEqual(result["portfolio"]["trade_count"], 2)
        self.assertEqual(len(result["ledger"]["executed_trade_scenarios"]), 4)
        self.assertAlmostEqual(result["ledger"]["ending_equity"], 10190)
        self.assertEqual(result["ledger"]["equity_curve"][3]["sale_receivables"], 2194)
        self.assertEqual(result["ledger"]["equity_curve"][5]["sale_receivables"], 0)

    def test_action_affected_symbol_excluded_before_allocation(self):
        from app.portfolio_backtest import reconcile_signal_portfolio
        inputs = dict(signals=[self.signal, dict(self.signal, symbol="BBB")],
                      rows_by_symbol=dict(self.rows, BBB=self.rows["AAA"]),
                      verified_sessions_by_symbol={"AAA":self.days,"BBB":self.days},
                      evaluation_date=self.days[-1], portfolio_sessions=self.days,
                      sector_by_symbol={"AAA":"Hydropower","BBB":"Banking"},
                      initial_capital=10000, max_positions=3, max_position_pct=0.2,
                      max_sector_pct=0.4, risk_per_trade_pct=0.01,
                      cost_assumptions_by_symbol={"AAA":{},"BBB":{}},
                      execution_config_by_symbol={"AAA":{},"BBB":{}},
                      scenario_runner=self.runner)
        action = dict(symbol="AAA", status="verified", source_id="synthetic",
                      available_at="2025-01-02T00:00:00+00:00")
        result = reconcile_signal_portfolio(portfolio_inputs=inputs,
            evidence_cutoff="2025-01-11T00:00:00+00:00", corporate_actions=[action], action_policy="retrospective_exclusion")
        self.assertEqual(result["portfolio"]["trade_count"], 1)
        self.assertEqual(result["portfolio"]["trades"][0]["symbol"], "BBB")
        self.assertEqual(result["corporate_action_excluded_signals"], [self.signal])
        self.assertAlmostEqual(result["ledger"]["ending_equity"], 10100)

    def test_future_action_cannot_filter_earlier_signal_in_pit_mode(self):
        from app.portfolio_backtest import reconcile_signal_portfolio
        action = dict(symbol="AAA", status="verified", source_id="synthetic",
                      available_at="2025-01-02T00:00:00+00:00")
        with self.assertRaisesRegex(ValueError, "future_action_requires_event_aware_replay"):
            reconcile_signal_portfolio(portfolio_inputs={"signals":[self.signal]},
                evidence_cutoff="2025-01-11T00:00:00+00:00",
                corporate_actions=[action])

if __name__ == "__main__":
    unittest.main()

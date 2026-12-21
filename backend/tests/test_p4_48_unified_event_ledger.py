import unittest
from app.unified_portfolio_event_engine import run_unified_portfolio_event_ledger


class UnifiedPortfolioEventEngineTests(unittest.TestCase):
    def setUp(self):
        self.days = ["2025-01-01", "2025-01-02", "2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08"]
        self.cutoff = "2025-01-08T15:00:00+05:45"
        self.base = {"status": "verified", "source_id": "source-1",
                     "available_at": "2025-01-01T09:00:00+05:45"}
        self.prices = {"AAA": [{"date": d, "close": 10} for d in self.days]}

    def trade(self, trade_id, side, day, settle, qty, price):
        return {**self.base, "trade_id": trade_id, "symbol": "AAA", "side": side,
                "trade_date": day, "settlement_date": settle, "quantity": qty,
                "price": price, "fees": 0}

    def action(self, action_id, kind, **kwargs):
        return {**self.base, "action_id": action_id, "symbol": "AAA",
                "action_type": kind, **kwargs}

    def run_ledger(self, **kwargs):
        args = dict(initial_cash=1000, initial_holdings={"AAA": {"quantity": 100, "average_cost": 10}},
                    trades=[], corporate_actions=[], price_rows_by_symbol=self.prices,
                    portfolio_sessions=self.days, as_of_date=self.days[-1],
                    evidence_cutoff=self.cutoff)
        args.update(kwargs)
        return run_unified_portfolio_event_ledger(**args)

    def test_record_date_entitlement_uses_settled_historical_holdings(self):
        buy = self.trade("buy-1", "BUY", self.days[1], self.days[3], 100, 10)
        bonus = self.action("bonus-1", "bonus", record_date=self.days[3],
                            listing_date=self.days[4], ratio=0.1)
        result = self.run_ledger(trades=[buy], corporate_actions=[bonus], initial_holdings={}, initial_cash=2000)
        self.assertEqual(result["corporate_action_entitlements"][0]["entitlement_quantity"], 100)
        self.assertEqual(result["equity_curve"][-1]["holdings"]["AAA"], 110)
        self.assertEqual(len(result["executed_trade_scenarios"]), 1)

    def test_unsettled_buy_is_not_in_record_date_entitlement(self):
        buy = self.trade("buy-1", "BUY", self.days[3], self.days[5], 20, 10)
        bonus = self.action("bonus-1", "bonus", record_date=self.days[3],
                            listing_date=self.days[4], ratio=0.1)
        result = self.run_ledger(trades=[buy], corporate_actions=[bonus])
        self.assertEqual(result["corporate_action_entitlements"][0]["entitlement_quantity"], 100)

    def test_dividend_uses_record_date_holdings_and_payment_date(self):
        dividend = self.action("div-1", "dividend", record_date=self.days[2],
                               payment_date=self.days[3], cash_per_share=2)
        result = self.run_ledger(corporate_actions=[dividend])
        self.assertEqual(result["equity_curve"][2]["cash"], 1000)
        self.assertEqual(result["equity_curve"][3]["cash"], 1200)
        self.assertEqual(result["corporate_action_entitlements"][0]["entitlement_quantity"], 100)

    def test_sell_proceeds_not_available_before_settlement(self):
        sell = self.trade("sell-1", "SELL", self.days[1], self.days[3], 50, 10)
        result = self.run_ledger(trades=[sell])
        self.assertEqual(result["equity_curve"][1]["cash"], 1000)
        self.assertEqual(result["equity_curve"][2]["cash"], 1000)
        self.assertEqual(result["equity_curve"][3]["cash"], 1500)

    def test_risk_limit_percentages_are_normalized_before_arithmetic(self):
        result = self.run_ledger(risk_limits={"max_position_pct": "0.5", "max_sector_pct": "0.8"})
        self.assertEqual(result["risk_limits"]["max_position_pct"], 0.5)
        self.assertEqual(result["risk_limits"]["max_sector_pct"], 0.8)

    def test_unrelated_symbol_settlement_does_not_block_record_date(self):
        self.prices["BBB"] = [{"date": d, "close": 10} for d in self.days]
        sale = self.trade("bbb-sale", "SELL", self.days[1], self.days[3], 10, 10)
        sale["symbol"] = "BBB"
        dividend = self.action("aaa-dividend", "dividend", record_date=self.days[2],
                               payment_date=self.days[3], cash_per_share=1)
        result = self.run_ledger(trades=[sale], corporate_actions=[dividend],
                                 initial_holdings={"AAA": {"quantity": 100, "average_cost": 10},
                                                    "BBB": {"quantity": 100, "average_cost": 10}})
        self.assertEqual(result["corporate_action_entitlements"][0]["symbol"], "AAA")

    def test_executed_sale_exposes_allocated_cost_and_realized_pnl(self):
        sell = self.trade("sell-1", "SELL", self.days[1], self.days[3], 50, 12)
        result = self.run_ledger(trades=[sell])
        executed = result["executed_trade_scenarios"][0]
        self.assertEqual(executed["allocated_cost"], 500)
        self.assertEqual(executed["realized_pnl"], 100)

    def test_unverified_and_lookahead_rejected(self):
        trade = self.trade("buy-1", "BUY", self.days[1], self.days[3], 1, 10)
        trade["status"] = "unverified"
        with self.assertRaisesRegex(ValueError, "not_verified"):
            self.run_ledger(trades=[trade])
        trade["status"] = "verified"
        trade["available_at"] = "2025-01-09T09:00:00+05:45"
        with self.assertRaisesRegex(ValueError, "lookahead"):
            self.run_ledger(trades=[trade])

    def test_duplicate_trade_and_insufficient_cash_rejected(self):
        trade = self.trade("buy-1", "BUY", self.days[1], self.days[3], 1, 10)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.run_ledger(trades=[trade, trade])
        too_large = self.trade("buy-2", "BUY", self.days[1], self.days[3], 1000, 10)
        with self.assertRaisesRegex(ValueError, "insufficient_cash"):
            self.run_ledger(trades=[too_large])

    def test_rights_payment_and_listing_are_separate(self):
        rights = self.action("rights-1", "rights", record_date=self.days[0],
                             subscription_payment_date=self.days[1], listing_date=self.days[3],
                             subscribed_quantity=20, subscription_price=5, ratio=0.5)
        result = self.run_ledger(corporate_actions=[rights])
        self.assertEqual(result["equity_curve"][1]["cash"], 900)
        self.assertEqual(result["equity_curve"][2]["holdings"]["AAA"], 100)
        self.assertEqual(result["equity_curve"][3]["holdings"]["AAA"], 120)

    def test_exact_common_date_benchmark_comparison(self):
        benchmark = [{"date": d, "close": 100 + i} for i, d in enumerate(self.days)]
        result = self.run_ledger(benchmark_rows=benchmark, benchmark_symbol="NEPSE")
        self.assertEqual(result["benchmark_comparison"]["common_date_count"], len(self.days))
        self.assertEqual(result["benchmark_comparison"]["classification"],
                         "descriptive_exact_common_date_comparison")


if __name__ == "__main__":
    unittest.main()

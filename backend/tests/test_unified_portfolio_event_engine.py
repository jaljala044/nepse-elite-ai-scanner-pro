from app.unified_portfolio_event_engine import run_unified_portfolio_event_ledger
import unittest

DAYS = ["2025-01-05", "2025-01-06", "2025-01-07", "2025-01-08", "2025-01-09"]

def replay(trades):
    return run_unified_portfolio_event_ledger(
        initial_cash=1000, initial_holdings={},
        trades=trades, corporate_actions=[],
        price_rows_by_symbol={"ABC": [{"date": d, "close": 100} for d in DAYS]},
        portfolio_sessions=DAYS, as_of_date=DAYS[-1],
        evidence_cutoff="2025-01-10T00:00:00+00:00")

def trade(side, start, end):
    return dict(trade_id=side, symbol="ABC", side=side, quantity=5,
                price=100, fees=0, trade_date=DAYS[start],
                settlement_date=DAYS[end], status="verified",
                source_id="synthetic-test", available_at="2025-01-09T12:00:00+00:00")

class UnifiedPortfolioEventTests(unittest.TestCase):
    def test_settlement_preserves_equity_and_cash(self):
        result = replay([trade("BUY", 0, 2), trade("SELL", 2, 4)])
        curve = result["equity_curve"]
        assert [x["equity"] for x in curve] == [1000] * 5
        assert [x["cash"] for x in curve] == [500, 500, 500, 500, 1000]
        assert curve[2]["sale_receivables"] == 500
        audit = result["settlement_audit"]
        self.assertTrue(any(x["type"] == "buy_shares_settled" and x["effective_date"] == DAYS[2] for x in audit))
        self.assertTrue(any(x["type"] == "sell_proceeds_settled" and x["effective_date"] == DAYS[4] for x in audit))

    def test_wrong_settlement_rejected(self):
        with self.assertRaisesRegex(ValueError, "t_plus_two"):
            replay([trade("BUY", 0, 1)])

    def test_post_asof_sale_settlement_remains_receivable(self):
        days=DAYS+["2025-01-12","2025-01-13"]
        sale=dict(trade_id="EXIT",symbol="ABC",side="SELL",quantity=5,price=100,fees=0,
                  trade_date=days[4],settlement_date=days[6],status="verified",
                  source_id="synthetic-test",available_at="2025-01-09T12:00:00+00:00")
        result=run_unified_portfolio_event_ledger(
            initial_cash=500,initial_holdings={"ABC":{"quantity":5,"average_cost":100}},
            trades=[sale],corporate_actions=[],
            price_rows_by_symbol={"ABC":[{"date":d,"close":100} for d in days[:5]]},
            portfolio_sessions=days,as_of_date=days[4],
            evidence_cutoff="2025-01-10T00:00:00+00:00")
        self.assertEqual(len(result["equity_curve"]),5)
        self.assertEqual(result["equity_curve"][-1]["cash"],500)
        self.assertEqual(result["equity_curve"][-1]["sale_receivables"],500)
        self.assertEqual(result["equity_curve"][-1]["holdings"],{})
        self.assertEqual(result["ending_equity"],1000)


    def test_opening_session_position_cap_uses_executed_buy_price(self):
        rows = [{"date": d, "close": 10 if i == 0 else 100} for i, d in enumerate(DAYS)]
        buys = [
            dict(trade("BUY", 0, 2), trade_id="B1", quantity=4),
            dict(trade("BUY", 0, 2), trade_id="B2", quantity=4),
        ]
        with self.assertRaisesRegex(ValueError, "position_cap_exceeded"):
            run_unified_portfolio_event_ledger(
                initial_cash=1000, initial_holdings={}, trades=buys,
                corporate_actions=[], price_rows_by_symbol={"ABC": rows},
                portfolio_sessions=DAYS, as_of_date=DAYS[-1],
                evidence_cutoff="2025-01-10T00:00:00+00:00",
                risk_limits={"max_position_pct": 0.6, "max_positions": 2})

    def test_split_adjusts_prior_close_before_same_session_risk_check(self):
        days = DAYS + ["2025-01-12", "2025-01-13"]
        rows = [{"date": d, "close": 100 if i < 3 else 50} for i, d in enumerate(days)]
        action = dict(action_id="SPLIT", symbol="ABC", action_type="split",
                      record_date=days[0], listing_date=days[2], ratio=2,
                      status="verified", source_id="synthetic-test",
                      available_at="2025-01-05T00:00:00+00:00")
        buy = dict(trade_id="POST-SPLIT", symbol="ABC", side="BUY", quantity=2,
                   price=50, fees=0, trade_date=days[3], settlement_date=days[5],
                   status="verified", source_id="synthetic-test",
                   available_at="2025-01-08T00:00:00+00:00")
        result = run_unified_portfolio_event_ledger(
            initial_cash=500, initial_holdings={"ABC": {"quantity": 5, "average_cost": 100}},
            trades=[buy], corporate_actions=[action],
            price_rows_by_symbol={"ABC": rows}, portfolio_sessions=days,
            as_of_date=days[-1], evidence_cutoff="2025-01-14T00:00:00+00:00",
            risk_limits={"max_position_pct": 0.6, "max_positions": 2})
        self.assertEqual(result["equity_curve"][-1]["holdings"]["ABC"], 12)
        self.assertEqual(result["ending_equity"], 1000)

    def test_bonus_credit_stays_with_record_date_linked_entry(self):
        days = DAYS + ["2025-01-12", "2025-01-13"]
        rows = [{"date": d, "close": 100 if i < 4 else 50} for i, d in enumerate(days)]
        first = dict(trade("BUY", 0, 2), trade_id="ENTRY-A", quantity=10)
        later = dict(trade("BUY", 1, 3), trade_id="ENTRY-B", quantity=5)
        bonus = dict(action_id="BONUS", symbol="ABC", action_type="bonus",
                     record_date=days[2], listing_date=days[4], ratio=1,
                     status="verified", source_id="synthetic-test",
                     available_at="2025-01-05T00:00:00+00:00")
        exit_a = dict(trade_id="EXIT-A", symbol="ABC", side="SELL", quantity=5, price=50, fees=0,
                       trade_date=days[4], settlement_date=days[6], status="verified",
                       source_id="synthetic-test", available_at="2025-01-14T00:00:00+00:00",
                       exit_entry_id="ENTRY-A")
        result = run_unified_portfolio_event_ledger(
            initial_cash=5000, initial_holdings={}, trades=[first, later, exit_a],
            corporate_actions=[bonus],
            price_rows_by_symbol={"ABC": rows}, portfolio_sessions=days,
            as_of_date=days[-1], evidence_cutoff="2025-01-14T00:00:00+00:00")
        self.assertEqual(result["executed_trade_scenarios"][-1]["quantity"], 20)
        self.assertEqual(result["equity_curve"][-1]["holdings"]["ABC"], 5)

    def test_unlinked_sale_invalidates_linked_entry_before_reuse(self):
        days = DAYS + ["2025-01-12", "2025-01-13", "2025-01-14", "2025-01-15"]
        rows = [{"date": d, "close": 100} for d in days[:7]]
        def make_trade(trade_id, side, start, settle, quantity):
            return dict(trade_id=trade_id, symbol="ABC", side=side, quantity=quantity,
                        price=100, fees=0, trade_date=days[start], settlement_date=days[settle],
                        status="verified", source_id="synthetic-test",
                        available_at="2025-01-13T00:00:00+00:00")
        entry_a = make_trade("ENTRY-A", "BUY", 0, 2, 10)
        unlinked_sale = make_trade("UNLINKED-SALE", "SELL", 3, 5, 10)
        entry_b = make_trade("ENTRY-B", "BUY", 4, 6, 10)
        stale_exit = make_trade("STALE-EXIT", "SELL", 6, 8, 10)
        stale_exit["exit_entry_id"] = "ENTRY-A"
        with self.assertRaisesRegex(ValueError, "linked_exit_entry_unavailable"):
            run_unified_portfolio_event_ledger(
                initial_cash=5000, initial_holdings={},
                trades=[entry_a, unlinked_sale, entry_b, stale_exit],
                corporate_actions=[], price_rows_by_symbol={"ABC": rows},
                portfolio_sessions=days, as_of_date=days[6],
                evidence_cutoff="2025-01-13T00:00:00+00:00")

    def test_paid_rights_carried_until_listing(self):
        action = dict(action_id="R", symbol="ABC", action_type="rights",
                      record_date=DAYS[0], subscription_payment_date=DAYS[1],
                      listing_date=DAYS[3], subscribed_quantity=2, ratio=0.5,
                      subscription_price=100, status="verified",
                      source_id="synthetic-test", available_at="2025-01-05T00:00:00+00:00")
        result = run_unified_portfolio_event_ledger(
            initial_cash=1000, initial_holdings={"ABC": {"quantity": 4, "average_cost": 100}},
            trades=[], corporate_actions=[action],
            price_rows_by_symbol={"ABC": [{"date": d, "close": 100} for d in DAYS]},
            portfolio_sessions=DAYS, as_of_date=DAYS[-1],
            evidence_cutoff="2025-01-10T00:00:00+00:00")
        curve = result["equity_curve"]
        assert [x["equity"] for x in curve] == [1400] * 5
        assert curve[1]["rights_paid_at_cost"] == 200
        assert curve[3]["rights_paid_at_cost"] == 0
        assert curve[3]["holdings"]["ABC"] == 6
        assert len(result["corporate_action_audit"]) == 2


    def test_event_ledger_api(self):
        from fastapi.testclient import TestClient
        from app.main import app
        client = TestClient(app)
        payload = dict(initial_cash=1000, initial_holdings={}, trades=[],
                       corporate_actions=[], price_rows_by_symbol={},
                       portfolio_sessions=DAYS, as_of_date=DAYS[-1],
                       evidence_cutoff="2025-01-10T00:00:00+00:00")
        response = client.post("/v1/research/portfolio/event-ledger", json=payload)
        assert response.status_code == 200
        assert response.json()["ending_equity"] == 1000
        assert response.json()["production_eligible"] is False
        payload["initial_cash"] = -1
        assert client.post("/v1/research/portfolio/event-ledger", json=payload).status_code == 422


    def test_split_preserves_equity(self):
        action = dict(action_id="S", symbol="ABC", action_type="split",
                      record_date=DAYS[0], listing_date=DAYS[2], ratio=2,
                      status="verified", source_id="synthetic-test",
                      available_at="2025-01-05T00:00:00+00:00")
        result = run_unified_portfolio_event_ledger(
            initial_cash=1000, initial_holdings={"ABC": {"quantity": 4, "average_cost": 100}},
            trades=[], corporate_actions=[action],
            price_rows_by_symbol={"ABC": [{"date": d, "close": 100 if i < 2 else 50}
                                         for i, d in enumerate(DAYS)]},
            portfolio_sessions=DAYS, as_of_date=DAYS[-1],
            evidence_cutoff="2025-01-10T00:00:00+00:00")
        self.assertEqual([x["equity"] for x in result["equity_curve"]], [1400] * 5)
        self.assertEqual(result["equity_curve"][2]["holdings"]["ABC"], 8)


    def test_auto_size_respects_risk_and_liquidity(self):
        buy = dict(trade("BUY", 0, 2), auto_size=True, stop=90,
                   liquidity_quantity_cap=3, fees=2)
        result = run_unified_portfolio_event_ledger(
            initial_cash=1000, initial_holdings={}, trades=[buy],
            corporate_actions=[],
            price_rows_by_symbol={"ABC": [{"date": d, "close": 100} for d in DAYS]},
            portfolio_sessions=DAYS, as_of_date=DAYS[-1],
            evidence_cutoff="2025-01-10T00:00:00+00:00",
            sector_by_symbol={"ABC": "finance"},
            risk_limits=dict(max_position_pct=0.5, max_sector_pct=0.5,
                             risk_per_trade_pct=0.025, max_positions=2,
                             max_drawdown_pct=0.15))
        self.assertEqual(result["sized_trades"][0]["quantity"], 2)
        self.assertEqual(result["equity_curve"][2]["holdings"]["ABC"], 2)
        self.assertEqual(result["ending_equity"], 998)


    def test_linked_exit_uses_sized_quantity(self):
        buy = dict(trade("BUY", 0, 2), auto_size=True, stop=90,
                   liquidity_quantity_cap=3, fees=2, signal_id="synthetic-signal")
        sell = dict(trade("SELL", 2, 4), exit_entry_id="BUY",
                    signal_id="synthetic-signal")
        result = run_unified_portfolio_event_ledger(
            initial_cash=1000, initial_holdings={}, trades=[buy, sell],
            corporate_actions=[],
            price_rows_by_symbol={"ABC": [{"date": d, "close": 100} for d in DAYS]},
            portfolio_sessions=DAYS, as_of_date=DAYS[-1],
            evidence_cutoff="2025-01-10T00:00:00+00:00",
            sector_by_symbol={"ABC": "finance"},
            risk_limits=dict(max_position_pct=0.5, max_sector_pct=0.5,
                             risk_per_trade_pct=0.025, max_positions=2,
                             max_drawdown_pct=0.15))
        self.assertEqual([t["quantity"] for t in result["executed_trade_scenarios"]], [2, 2])
        self.assertEqual(result["equity_curve"][-1]["holdings"], {})
        self.assertEqual(result["ending_equity"], 998)


    def test_bonus_adjusted_linked_exit(self):
        days = DAYS + ["2025-01-12", "2025-01-13"]
        buy = trade("BUY", 0, 2)
        sell = dict(trade("SELL", 4, 4), settlement_date=days[6],
                    exit_entry_id="BUY", price=50)
        action = dict(action_id="B", symbol="ABC", action_type="bonus",
                      record_date=days[2], listing_date=days[3], ratio=1,
                      status="verified", source_id="synthetic-test",
                      available_at="2025-01-05T00:00:00+00:00")
        result = run_unified_portfolio_event_ledger(
            initial_cash=1000, initial_holdings={}, trades=[buy,sell],
            corporate_actions=[action],
            price_rows_by_symbol={"ABC": [{"date": d, "close": 100 if i < 3 else 50}
                                         for i,d in enumerate(days)]},
            portfolio_sessions=days, as_of_date=days[-1],
            evidence_cutoff="2025-01-14T00:00:00+00:00")
        self.assertEqual(result["executed_trade_scenarios"][-1]["quantity"], 10)
        self.assertEqual(result["ending_equity"], 1000)
        self.assertEqual(result["equity_curve"][-1]["holdings"], {})


    def test_signal_reconciliation_empty_portfolio(self):
        from app.portfolio_backtest import reconcile_signal_portfolio
        inputs = dict(signals=[], rows_by_symbol={}, verified_sessions_by_symbol={},
                      evaluation_date=DAYS[-1], portfolio_sessions=DAYS,
                      sector_by_symbol={}, initial_capital=1000, max_positions=2,
                      max_position_pct=0.5, max_sector_pct=0.5,
                      risk_per_trade_pct=0.025, cost_assumptions_by_symbol={},
                      execution_config_by_symbol={})
        result = reconcile_signal_portfolio(
            portfolio_inputs=inputs, evidence_cutoff="2025-01-10T00:00:00+00:00")
        self.assertEqual(result["ledger"]["ending_equity"], 1000)
        self.assertFalse(result["production_eligible"])
        with self.assertRaisesRegex(ValueError, "corporate_action_aware_signal_sizing"):
            reconcile_signal_portfolio(portfolio_inputs=inputs,
                evidence_cutoff="2025-01-10T00:00:00+00:00", corporate_actions=[{}])

    def test_malformed_portfolio_session_date_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "invalid_portfolio_session"):
            run_unified_portfolio_event_ledger(
                initial_cash=1000, initial_holdings={}, trades=[],
                corporate_actions=[], price_rows_by_symbol={"ABC": [{"date": d, "close": 100} for d in DAYS]},
                portfolio_sessions=["2025-01-05T00:00:00"] + DAYS[1:],
                as_of_date=DAYS[-1], evidence_cutoff="2025-01-10T00:00:00+00:00")

    def test_price_after_evidence_cutoff_is_rejected(self):
        rows=[{"date":d,"close":100,"status":"verified","source_id":"synthetic-test",
               "available_at":"2025-01-11T00:00:00+00:00"} if d==DAYS[-1]
              else {"date":d,"close":100} for d in DAYS]
        with self.assertRaisesRegex(ValueError,"price_lookahead"):
            run_unified_portfolio_event_ledger(
                initial_cash=1000,initial_holdings={},trades=[],corporate_actions=[],
                price_rows_by_symbol={"ABC":rows},portfolio_sessions=DAYS,
                as_of_date=DAYS[-1],evidence_cutoff="2025-01-10T00:00:00+00:00")

    def test_price_availability_cannot_precede_its_session(self):
        rows=[{"date":d,"close":100,"status":"verified","source_id":"synthetic-test",
               "available_at":"2025-01-04T18:00:00+00:00"} if d==DAYS[-1]
              else {"date":d,"close":100} for d in DAYS]
        with self.assertRaisesRegex(ValueError,"price_available_before_session"):
            run_unified_portfolio_event_ledger(
                initial_cash=1000,initial_holdings={},trades=[],corporate_actions=[],
                price_rows_by_symbol={"ABC":rows},portfolio_sessions=DAYS,
                as_of_date=DAYS[-1],evidence_cutoff="2025-01-10T00:00:00+00:00")

    def test_date_close_only_prices_are_explicitly_unverified(self):
        result=replay([])
        self.assertEqual(result["price_availability_status"],"UNVERIFIED_DATE_CLOSE_ONLY")

    def test_benchmark_after_evidence_cutoff_is_rejected(self):
        benchmark=[{"date":d,"close":100,"status":"verified","source_id":"synthetic-test",
                    "available_at":"2025-01-11T00:00:00+00:00"} for d in DAYS]
        with self.assertRaisesRegex(ValueError,"benchmark_lookahead"):
            run_unified_portfolio_event_ledger(
                initial_cash=1000,initial_holdings={},trades=[],
                corporate_actions=[],
                price_rows_by_symbol={"ABC":[{"date":d,"close":100} for d in DAYS]},
                portfolio_sessions=DAYS,as_of_date=DAYS[-1],
                evidence_cutoff="2025-01-10T00:00:00+00:00",
                benchmark_rows=benchmark,benchmark_symbol="NEPSE")

    def test_linked_bonus_exit_preserves_other_entry_quantity_and_cost_basis(self):
        days=DAYS+["2025-01-12","2025-01-13"]
        def make_trade(trade_id,side,trade_day,settle_day,quantity,price,**extra):
            return dict(trade_id=trade_id,symbol="ABC",side=side,quantity=quantity,
                price=price,fees=0,trade_date=trade_day,settlement_date=settle_day,
                status="verified",source_id="synthetic-test",
                available_at="2025-01-09T12:00:00+00:00",**extra)
        trades=[
            make_trade("A","BUY",days[0],days[2],10,100),
            make_trade("B","BUY",days[1],days[3],5,100),
            make_trade("EXIT_A","SELL",days[4],days[6],20,100,exit_entry_id="A"),
        ]
        action=dict(action_id="BONUS_A",symbol="ABC",action_type="bonus",
            record_date=days[2],listing_date=days[3],ratio=1.0,
            status="verified",source_id="synthetic-action",
            available_at="2025-01-09T12:00:00+00:00")
        result=run_unified_portfolio_event_ledger(
            initial_cash=5000,initial_holdings={},trades=trades,
            corporate_actions=[action],
            price_rows_by_symbol={"ABC":[{"date":d,"close":100} for d in days[:5]]},
            portfolio_sessions=days,as_of_date=days[4],
            evidence_cutoff="2025-01-10T00:00:00+00:00")
        self.assertEqual(result["equity_curve"][-1]["holdings"]["ABC"],5)
        self.assertEqual(result["ending_cost_basis"]["ABC"],500)
        sale=next(x for x in result["executed_trade_scenarios"] if x["trade_id"]=="EXIT_A")
        self.assertEqual(sale["quantity"],20)
        self.assertEqual(sale["allocated_cost"],1000)
        self.assertEqual(sale["realized_pnl"],1000)

    def test_same_session_split_rebases_prior_close_for_risk_exposure(self):
        days=DAYS
        trade=dict(trade_id="POST_SPLIT_BUY",symbol="ABC",side="BUY",quantity=10,
            price=50,fees=0,trade_date=days[1],settlement_date=days[3],
            stop=40,status="verified",source_id="synthetic-buy",
            available_at="2025-01-09T12:00:00+00:00")
        split=dict(action_id="SPLIT",symbol="ABC",action_type="split",
            record_date=days[0],listing_date=days[1],ratio=2,
            status="verified",source_id="synthetic-split",
            available_at="2025-01-09T12:00:00+00:00")
        prices=[{"date":days[0],"close":100}]+[{"date":d,"close":50} for d in days[1:]]
        result=run_unified_portfolio_event_ledger(
            initial_cash=2000,initial_holdings={"ABC":{"quantity":5,"average_cost":100}},
            trades=[trade],corporate_actions=[split],
            price_rows_by_symbol={"ABC":prices},portfolio_sessions=days,
            as_of_date=days[-1],evidence_cutoff="2025-01-10T00:00:00+00:00",
            limits={"max_position_pct":.55,"max_sector_pct":.55,
                    "risk_per_trade_pct":.25,"max_positions":2,"max_drawdown_pct":.2},
            sectors={"ABC":"Hydro"})
        self.assertEqual(result["equity_curve"][-1]["holdings"]["ABC"],20)
        self.assertEqual(result["executed_trade_scenarios"][0]["quantity"],10)

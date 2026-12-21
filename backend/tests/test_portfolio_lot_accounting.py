import unittest
from copy import deepcopy
from decimal import Decimal
from app.portfolio_lot_accounting import reconcile_lots
from app.portfolio_lot_reconciliation import reconcile_ledger_lots
from app.lot_dividend_replay import replay_lot_dividends

class LotAccountingTests(unittest.TestCase):
    def setUp(self):
        now="2024-05-07T17:00:00+05:45"
        e=dict(status="verified",source_id="synthetic",available_at=now)
        self.args=dict(assessment_time=now,lots=[
            dict(e,lot_id="A",symbol="AAA",quantity=500,total_cost=90000,acquisition_date="2024-05-01",settlement_date="2024-05-05"),
            dict(e,lot_id="B",symbol="AAA",quantity=500,total_cost=100000,acquisition_date="2024-05-02",settlement_date="2024-05-06")],
            sales=[dict(e,sale_id="S",symbol="AAA",trade_date="2024-05-07",quantity=600,price=250,fees=100,
                allocations=[dict(lot_id="A",quantity=500),dict(lot_id="B",quantity=100)])],
            marks={"AAA":dict(e,symbol="AAA",date="2024-05-07",close=250)})
    def test_cost_conservation(self):
        r=reconcile_lots(**self.args)
        self.assertEqual(Decimal(r["realized"][0]["realized_pnl"]),39900)
        self.assertEqual(Decimal(r["remaining_lots"][0]["remaining_cost"]),80000)
        self.assertEqual(Decimal(r["remaining_lots"][0]["unrealized_pnl"]),20000)
        self.assertFalse(r["production_eligible"])
    def test_duplicate_sale(self):
        self.args["sales"]*=2
        with self.assertRaisesRegex(ValueError,"invalid_sale_sequence"): reconcile_lots(**self.args)
    def test_oversold(self):
        s=deepcopy(self.args["sales"][0])
        s.update(sale_id="S2",quantity=1,allocations=[dict(lot_id="A",quantity=1)])
        self.args["sales"].append(s)
        with self.assertRaisesRegex(ValueError,"lot_unavailable_or_oversold"): reconcile_lots(**self.args)
    def test_unsettled(self):
        self.args["sales"][0]["trade_date"]="2024-05-05"
        with self.assertRaisesRegex(ValueError,"lot_unavailable_or_oversold"): reconcile_lots(**self.args)
    def test_missing_mark(self):
        self.args["marks"]={}
        self.assertIsNone(reconcile_lots(**self.args)["remaining_lots"][0]["unrealized_pnl"])

class LotLedgerReconciliationTests(unittest.TestCase):
    def scenario(self):
        days=["2025-01-05","2025-01-06","2025-01-07","2025-01-08","2025-01-09","2025-01-12","2025-01-13"]
        now=days[-1]+"T18:00:00+05:45"
        evidence=dict(status="verified",source_id="synthetic",available_at=now)
        buy=dict(evidence,trade_id="B",symbol="ABC",side="BUY",quantity=10,price=100,fees=0,
                 trade_date=days[0],settlement_date=days[2])
        sale=dict(evidence,trade_id="S",symbol="ABC",side="SELL",quantity=4,price=150,fees=0,
                  trade_date=days[3],settlement_date=days[5])
        inputs=dict(initial_cash=2000,initial_holdings={},trades=[buy,sale],corporate_actions=[],
                    price_rows_by_symbol={"ABC":[dict(date=d,close=100) for d in days]},
                    portfolio_sessions=days,as_of_date=days[-1],evidence_cutoff=now)
        lots=[dict(evidence,lot_id="B",symbol="ABC",quantity=10,total_cost=1000,
                   acquisition_date=days[0],settlement_date=days[2])]
        sales=[dict(evidence,sale_id="S",symbol="ABC",trade_date=days[3],settlement_date=days[5],
                    quantity=4,price=150,fees=0,allocations=[dict(lot_id="B",quantity=4)])]
        marks={"ABC":dict(evidence,symbol="ABC",date=days[-1],close=100)}
        return inputs,lots,sales,marks
    def test_matching_sale_settlement_reconciles(self):
        inputs,lots,sales,marks=self.scenario()
        result=reconcile_ledger_lots(ledger_inputs=inputs,lots=lots,sales=sales,marks=marks)
        self.assertTrue(result["quantity_reconciled"])
        self.assertFalse(result["production_eligible"])
    def test_mismatched_sale_settlement_is_rejected(self):
        inputs,lots,sales,marks=self.scenario()
        sales[0]["settlement_date"]="2025-01-09"
        with self.assertRaisesRegex(ValueError,"sale_settlement_mismatch"):
            reconcile_ledger_lots(ledger_inputs=inputs,lots=lots,sales=sales,marks=marks)

class LotDividendReplayTests(unittest.TestCase):
    def test_pending_sale_after_record_date_does_not_remove_entitlement(self):
        days=["2025-01-05","2025-01-06","2025-01-07","2025-01-08","2025-01-09"]
        now=days[2]+"T18:00:00+05:45"
        evidence=dict(status="verified",source_id="synthetic",available_at=now)
        lots=[dict(evidence,lot_id="L1",symbol="ABC",quantity=10,total_cost=1000,
                   acquisition_date="2025-01-02",settlement_date="2025-01-03")]
        sales=[dict(evidence,sale_id="S1",symbol="ABC",trade_date=days[1],
                    settlement_date=days[3],quantity=5,price=120,fees=0,
                    allocations=[dict(lot_id="L1",quantity=5)])]
        actions=[dict(evidence,action_id="D1",symbol="ABC",action_type="dividend",
                      record_date=days[0],payment_date=days[4],cash_per_share=2)]
        result=replay_lot_dividends(lots=lots,sales=sales,actions=actions,
                                    sessions=days,assessment_time=now)
        self.assertEqual(result["entitlements"][0]["lot_entitlements"],{"L1":10})
        self.assertEqual(result["entitlements"][0]["gross_dividend"],"20")
        self.assertFalse(result["production_eligible"])

    def test_lot_settling_on_record_date_is_withheld(self):
        days=["2025-01-05","2025-01-06","2025-01-07","2025-01-08","2025-01-09"]
        now=days[2]+"T18:00:00+05:45"
        evidence=dict(status="verified",source_id="synthetic",available_at=now)
        lots=[dict(evidence,lot_id="L1",symbol="ABC",quantity=10,total_cost=1000,
                   acquisition_date="2025-01-02",settlement_date=days[0])]
        actions=[dict(evidence,action_id="D1",symbol="ABC",action_type="dividend",
                      record_date=days[0],payment_date=days[4],cash_per_share=2)]
        with self.assertRaisesRegex(ValueError,"record_date_lot_settlement_ambiguous"):
            replay_lot_dividends(lots=lots,sales=[],actions=actions,
                                 sessions=days,assessment_time=now)

    def test_valuation_date_is_separate_from_evidence_cutoff(self):
        fixture=LotAccountingTests()
        fixture.setUp()
        args=deepcopy(fixture.args)
        args["assessment_time"]="2024-05-08T17:00:00+05:45"
        result=reconcile_lots(**args,valuation_date="2024-05-07")
        self.assertEqual(result["remaining_lots"][0]["unrealized_pnl"],"20000")
        with self.assertRaisesRegex(ValueError,"invalid_mark"):
            reconcile_lots(**args)

    def test_sale_evidence_cannot_predate_trade_date(self):
        fixture=LotAccountingTests()
        fixture.setUp()
        args=deepcopy(fixture.args)
        args["sales"][0]["trade_date"]="2024-05-06"
        args["sales"][0]["available_at"]="2024-05-05T17:00:00+05:45"
        with self.assertRaisesRegex(ValueError,"sale_evidence_predates_trade"):
            reconcile_lots(**args)

    def test_default_valuation_date_uses_nepal_local_timezone(self):
        fixture=LotAccountingTests()
        fixture.setUp()
        args=deepcopy(fixture.args)
        args["assessment_time"]="2024-05-06T20:00:00Z"
        for key in ("lots","sales","marks"):
            for row in args[key]:
                row["available_at"]="2024-05-06T19:00:00Z"
        result=reconcile_lots(**args)
        self.assertEqual(result["remaining_lots"][0]["unrealized_pnl"],"20000")

    def test_dividend_payment_status_uses_nepal_local_assessment_date(self):
        days=["2025-01-05","2025-01-06","2025-01-07","2025-01-08","2025-01-09","2025-01-10"]
        now="2025-01-09T20:00:00Z"
        evidence=dict(status="verified",source_id="synthetic",available_at=now)
        lots=[dict(evidence,lot_id="L1",symbol="ABC",quantity=10,total_cost=1000,
                   acquisition_date="2025-01-02",settlement_date="2025-01-03")]
        actions=[dict(evidence,action_id="D1",symbol="ABC",action_type="dividend",
                      record_date=days[0],payment_date=days[5],cash_per_share=2)]
        result=replay_lot_dividends(lots=lots,sales=[],actions=actions,
                                    sessions=days,assessment_time=now)
        self.assertEqual(result["entitlements"][0]["status"],"PAYMENT_DUE_OR_PAST_UNCONFIRMED")

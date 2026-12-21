import unittest
from datetime import date,timedelta
from decimal import Decimal
from app.chronological_lot_replay import replay_lot_events

class ChronologicalLotTests(unittest.TestCase):
    def setUp(self):
        self.days=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(20)]
        self.now=self.days[-1]+"T18:00:00+05:45"
    def event(self,i,kind,**kw):
        return dict(event_id=str(i),date=self.days[i],type=kind,symbol="AAA",status="verified",source_id="synthetic",available_at=self.days[i]+"T17:00:00+05:45",**kw)
    def run_events(self,events,cash=30000):
        return replay_lot_events(events=events,sessions=self.days,assessment_time=self.now,initial_cash=cash)
    def history(self):
        return [
            self.event(0,"buy",quantity=100,total_cost=20000,settlement_date=self.days[2]),
            self.event(3,"sell",quantity=40,price=250,fees=100,allocations=[dict(lot_id="0",quantity=40)],settlement_date=self.days[5]),
            self.event(6,"record",action_id="B",action_type="bonus",ratio=".2"),
            self.event(7,"credit",action_id="B",quantities={"0":12}),
            self.event(8,"record",action_id="R",action_type="rights",ratio=".25",subscription_price=100),
            self.event(9,"rights_payment",action_id="R",subscriptions={"0":18},amount=1800),
            self.event(10,"credit",action_id="R",quantities={"0":18}),
            self.event(11,"record",action_id="S",action_type="split",ratio=2),
            self.event(12,"credit",action_id="S",quantities={"0":180}),
            self.event(13,"record",action_id="D",action_type="dividend",cash_per_share=5),
            self.event(14,"credit",action_id="D",net_amount=855)]
    def test_full_history(self):
        r=self.run_events(self.history())
        self.assertEqual(r["lots"]["0"]["quantity"],180)
        self.assertEqual(Decimal(r["lots"]["0"]["cost"]),13800)
        self.assertEqual(Decimal(r["realized"][0]["pnl"]),1900)
        self.assertEqual(Decimal(r["available_cash"]),18955)
        self.assertEqual(r["pending_action_ids"],[])
    def test_insufficient_purchase(self):
        with self.assertRaisesRegex(ValueError,"insufficient_purchase_cash"): self.run_events(self.history(),100)
    def test_unsettled_sale_cannot_fund_buy(self):
        events=self.history()[:2]+[self.event(4,"buy",quantity=1,total_cost=1,settlement_date=self.days[6])]
        with self.assertRaisesRegex(ValueError,"insufficient_purchase_cash"): self.run_events(events,20000)
    def test_wrong_credit(self):
        events=self.history()
        events[3]["quantities"]={"0":13}
        with self.assertRaisesRegex(ValueError,"credit_quantity_mismatch"): self.run_events(events)
    def test_record_during_settlement(self):
        events=self.history()[:2]+[self.event(4,"record",action_id="B",action_type="bonus",ratio=".2")]
        with self.assertRaisesRegex(ValueError,"ambiguous_record_date"): self.run_events(events)
    def test_insufficient_rights_funding(self):
        events=[self.event(0,"buy",quantity=100,total_cost=20000,settlement_date=self.days[2]),
                self.event(3,"record",action_id="R",action_type="rights",ratio=".25",subscription_price=100),
                self.event(4,"rights_payment",action_id="R",subscriptions={"0":25},amount=2500)]
        with self.assertRaisesRegex(ValueError,"insufficient_rights_cash"): self.run_events(events,20000)

    def same_day_buys(self):
        a=self.event(0,"buy",quantity=10,total_cost=1000,settlement_date=self.days[2],event_time=self.days[0]+"T11:00:00+05:45")
        b=dict(a,event_id="second",event_time=self.days[0]+"T12:00:00+05:45")
        return [a,b]
    def test_multiple_intraday_buys(self):
        result=self.run_events(self.same_day_buys())
        self.assertEqual(len(result["lots"]),2)
        self.assertEqual(Decimal(result["available_cash"]),28000)
    def test_intraday_missing_timestamp(self):
        events=self.same_day_buys()
        del events[1]["event_time"]
        with self.assertRaisesRegex(ValueError,"intraday_timestamp_required"): self.run_events(events)
    def test_intraday_equal_or_reversed(self):
        events=self.same_day_buys()
        for stamp in (events[0]["event_time"],self.days[0]+"T10:00:00+05:45"):
            events[1]["event_time"]=stamp
            with self.assertRaisesRegex(ValueError,"ambiguous_event_timestamp_order"): self.run_events(events)
    def test_event_after_evidence(self):
        events=self.same_day_buys()
        events[1]["event_time"]=self.days[0]+"T18:00:00+05:45"
        with self.assertRaisesRegex(ValueError,"invalid_event_timestamp"): self.run_events(events)
    def test_t_plus_two_proceeds_remain_receivable_on_settlement_day(self):
        events = self.history()[:2]
        result = replay_lot_events(events=events, sessions=self.days[:6],
                                   assessment_time=self.days[5] + "T12:00:00+05:45",
                                   initial_cash=30000)
        self.assertEqual(Decimal(result["available_cash"]), Decimal("10000"))
        self.assertEqual(Decimal(result["sale_receivables"]), Decimal("9900"))

    def test_settlement_day_cash_not_available(self):
        settled_day=replay_lot_events(events=self.history()[:2],sessions=self.days[:6],
            assessment_time=self.days[5]+"T12:00:00+05:45",initial_cash=30000)
        self.assertEqual(Decimal(settled_day["available_cash"]),Decimal("10000"))
        self.assertEqual(Decimal(settled_day["sale_receivables"]),Decimal("9900"))
        events=self.history()[:2]+[self.event(5,"buy",quantity=1,total_cost=1,settlement_date=self.days[7])]
        with self.assertRaisesRegex(ValueError,"insufficient_purchase_cash"): self.run_events(events,20000)

    def test_future_settlement_session_is_allowed_and_receivable(self):
        events=[
            self.event(0,"buy",quantity=100,total_cost=20000,settlement_date=self.days[2]),
            self.event(3,"sell",quantity=40,price=250,fees=100,
                       allocations=[dict(lot_id="0",quantity=40)],settlement_date=self.days[5]),
        ]
        result=replay_lot_events(events=events,sessions=self.days[:6],
            assessment_time=self.days[4]+"T12:00:00+05:45",initial_cash=30000)
        self.assertEqual(Decimal(result["available_cash"]),Decimal("10000"))
        self.assertEqual(Decimal(result["sale_receivables"]),Decimal("9900"))

    def test_unpaid_rights_lapse_requires_verified_post_deadline_event(self):
        events=[
            self.event(0,"buy",quantity=100,total_cost=20000,settlement_date=self.days[2]),
            self.event(3,"record",action_id="R",action_type="rights",ratio=".25",
                       subscription_price=100,subscription_deadline=self.days[4]),
            self.event(5,"rights_lapse",action_id="R"),
            self.event(6,"sell",quantity=10,price=250,fees=0,
                       allocations=[dict(lot_id="0",quantity=10)],settlement_date=self.days[8]),
        ]
        result=self.run_events(events)
        self.assertEqual(result["pending_action_ids"],[])
        self.assertEqual(result["lots"]["0"]["quantity"],90)

    def test_paid_rights_cannot_be_lapsed(self):
        events=[
            self.event(0,"buy",quantity=100,total_cost=20000,settlement_date=self.days[2]),
            self.event(3,"record",action_id="R",action_type="rights",ratio=".25",
                       subscription_price=100,subscription_deadline=self.days[4]),
            self.event(5,"rights_payment",action_id="R",subscriptions={"0":10},amount=1000),
            self.event(6,"rights_lapse",action_id="R"),
        ]
        with self.assertRaisesRegex(ValueError,"rights_lapse_not_permitted"):
            self.run_events(events)

    def test_sale_after_same_day_record_is_withheld_as_ambiguous(self):
        record = self.event(6,"record",action_id="D",action_type="dividend",cash_per_share=5,
                            event_time=self.days[6]+"T10:00:00+05:45")
        record["event_id"] = "record-D"
        sale = self.event(6,"sell",quantity=10,price=250,fees=0,
                          allocations=[dict(lot_id="0",quantity=10)],settlement_date=self.days[8],
                          event_time=self.days[6]+"T11:00:00+05:45")
        sale["event_id"] = "sale-D"
        events=[
            self.event(0,"buy",quantity=100,total_cost=20000,settlement_date=self.days[2]),
            record,
            sale,
        ]
        with self.assertRaisesRegex(ValueError,"ambiguous_record_date"):
            self.run_events(events)

    def test_event_timestamps_are_validated_in_nepal_market_timezone(self):
        events=[
            self.event(0,"buy",quantity=10,total_cost=1000,settlement_date=self.days[2],
                       event_time=self.days[0]+"T00:15:00+05:45"),
            self.event(3,"record",action_id="D",action_type="dividend",cash_per_share=1,
                       event_time="2024-01-03T18:30:00Z"),
        ]
        events[1]["available_at"]="2024-01-03T18:40:00Z"
        result=self.run_events(events)
        self.assertEqual(result["record_entitlements"]["D"],10)

    def test_utc_assessment_uses_nepal_local_settlement_date(self):
        sessions=self.days+["2024-01-21"]
        events=[
            self.event(0,"buy",quantity=100,total_cost=20000,settlement_date=self.days[2]),
            self.event(17,"sell",quantity=10,price=250,fees=0,
                       allocations=[dict(lot_id="0",quantity=10)],settlement_date=self.days[19]),
        ]
        result=replay_lot_events(events=events,sessions=sessions,
            assessment_time="2024-01-20T20:00:00Z",initial_cash=30000)
        self.assertEqual(Decimal(result["available_cash"]),Decimal("12500"))
        self.assertEqual(Decimal(result["sale_receivables"]),Decimal("0"))

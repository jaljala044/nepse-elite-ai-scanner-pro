import unittest
from app.portfolio_broker_alerts import review_holding_broker_flow

class PortfolioBrokerAlertTests(unittest.TestCase):
    def setUp(self):
        self.now="2025-02-01T16:00:00+05:45"
        self.evidence=dict(symbol="AAA",status="verified",source_id="synthetic",available_at=self.now)
        self.records=[dict(self.evidence,window=w,start_at=start,end_at="2025-02-01T15:00:00+05:45",
                           complete=True,broker_numbers=[42,58],buy_turnover=20,sell_turnover=80)
                      for w,start in [("1D","2025-02-01T11:00:00+05:45"),
                                      ("1W","2025-01-26T11:00:00+05:45"),
                                      ("1M","2025-01-01T11:00:00+05:45")]]
    def review(self,records=None,price=None):
        return review_holding_broker_flow(symbol="AAA",records=self.records if records is None else records,
                                         assessment_time=self.now,price_evidence=price)
    def test_distribution(self):
        self.assertEqual(self.review()["action"],"DISTRIBUTION_RISK_REVIEW")
    def test_exit(self):
        self.assertEqual(self.review(price=dict(self.evidence,close=90,support=100))["action"],"EXIT_REVIEW")
    def test_accumulation(self):
        self.assertEqual(self.review([dict(r,buy_turnover=80,sell_turnover=20) for r in self.records])["action"],"ACCUMULATION_WATCH")
    def test_missing_window(self):
        self.assertEqual(self.review(self.records[:2])["action"],"UNKNOWN")
    def test_different_cohort(self):
        self.assertEqual(self.review(self.records[:2]+[dict(self.records[2],broker_numbers=[34])])["action"],"UNKNOWN")
    def test_boolean_broker_number_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "invalid_broker_cohort"):
            self.review([dict(self.records[0], broker_numbers=[True])])

    def test_incomplete_duplicate_window_is_rejected_in_both_orders(self):
        incomplete = dict(self.records[0], complete=False)
        complete = dict(self.records[0], complete=True)
        for records in ([incomplete, complete], [complete, incomplete]):
            with self.subTest(records=records):
                with self.assertRaisesRegex(ValueError, "invalid_or_duplicate_window"):
                    self.review(records)

    def test_future_evidence(self):
        with self.assertRaisesRegex(ValueError,"lookahead"):
            self.review([dict(self.records[0],available_at="2025-02-02T16:00:00+05:45")])

    def test_equivalent_window_end_instants_are_comparable(self):
        records=[dict(r) for r in self.records]
        records[1]["end_at"]="2025-02-01T09:15:00Z"
        records[2]["end_at"]="2025-02-01T14:15:00+05:00"
        result=self.review(records)
        self.assertTrue(result["comparable_short_windows"])
        self.assertEqual(result["action"],"DISTRIBUTION_RISK_REVIEW")

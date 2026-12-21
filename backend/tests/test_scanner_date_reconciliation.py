import unittest
from app.scanner_date_reconciliation import reconcile_dates

class DateReconciliationTests(unittest.TestCase):
    def test_missing(self):
        result=reconcile_dates([dict(symbol="ABC",date="2026-07-25")],{},"2026-11-27T00:00:00Z")
        self.assertEqual(result["accepted"],[])
        self.assertEqual(result["quarantined"][0]["date"],"2026-07-25")
        self.assertFalse(result["production_eligible"])

    def test_future_session_bar_is_quarantined_even_if_availability_is_backdated(self):
        day="2025-01-10"
        evidence=dict(status="verified",source_id="synthetic",available_at="2025-01-01T17:00:00+05:45")
        row=dict(evidence,symbol="ABC",date=day,basis_id="B",price_basis="corporate_action_reviewed")
        session=dict(evidence,date=day,traded=True)
        result=reconcile_dates([row],{day:session},"2025-01-03T17:00:00+05:45")
        self.assertEqual(result["accepted"],[])
        self.assertEqual(result["quarantined"][0]["reason"],"future_bar_session")

    def test_row_availability_cannot_predate_its_session(self):
        day="2025-01-02"
        evidence=dict(status="verified",source_id="synthetic",available_at="2025-01-03T18:00:00+05:45")
        row=dict(evidence,symbol="ABC",date=day,basis_id="B",
                 price_basis="corporate_action_reviewed",
                 available_at="2025-01-01T17:00:00+05:45")
        session=dict(evidence,date=day,traded=True)
        result=reconcile_dates([row],{day:session},"2025-01-03T18:00:00+05:45")
        self.assertEqual(result["accepted"],[])
        self.assertEqual(result["quarantined"][0]["reason"],"bar_available_before_session")

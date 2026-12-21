import unittest
from app.idpat_horizon_research import broker_persistence,horizon_review

class HorizonResearchTests(unittest.TestCase):
    def test_missing_flow(self):
        self.assertEqual(broker_persistence([],["2025-01-0"+str(i) for i in range(1,6)],"ABC","2025-02-01T00:00:00Z"),"UNKNOWN")
    def test_broker_observation_cannot_predate_claimed_session(self):
        sessions = ["2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05"]
        records = [dict(symbol="AAA", session=d, broker_ids=[1,2],
                        observed_at="2026-10-31T16:00:00Z",
                        available_at="2026-10-31T17:00:00Z",
                        status="verified", source_id="synthetic",
                        coverage_complete=True, buy_turnover=300, sell_turnover=100)
                   for d in sessions]
        with self.assertRaisesRegex(ValueError, "broker_evidence_predates_session"):
            broker_persistence(records, sessions, "AAA", "2026-11-06T12:00:00+05:45")

    def test_missing_bars(self):
        result=horizon_review([],"2025-02-01T00:00:00Z")
        self.assertEqual(len(result["plans"]),4)
        self.assertTrue(all(p["action"]=="NO_TRADE" and p["T1"] is None for p in result["plans"].values()))

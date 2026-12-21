import unittest
from app.scanner_common_cohort import METHODS,run_common_cohort
from app.scanner_cohort_metrics import audit_cohort
from app.scanner_broker_normalization import normalize_broker_day

class CohortTests(unittest.TestCase):
    def test_master_not_independent_vote(self):
        d=dict(symbol="ABC",horizon="swing",decision_time="2025-01-01T12:00:00Z")
        adapters={m:(lambda x,m=m:dict(symbol=x["symbol"],horizon=x["horizon"],available_at=x["decision_time"],evidence_id=m,direction="BEARISH" if m=="MASTER" else "BULLISH")) for m in METHODS}
        result=run_common_cohort([d],adapters)
        self.assertEqual(result["rows"][0]["confluence"]["state"],"ALIGNED")
        self.assertEqual(audit_cohort(result)["complete_decisions"],1)
        with self.assertRaises(ValueError): run_common_cohort([d,d],adapters)

    def test_unknown_direction_coverage_is_case_insensitive(self):
        cohort={"rows":[{"reviews":{m:{"direction":"BULLISH"} for m in METHODS}}]}
        cohort["rows"][0]["reviews"]["MASTER"]["direction"]="unknown"
        result=audit_cohort(cohort)
        self.assertEqual(result["coverage"]["MASTER"]["unknown"],1)
        self.assertEqual(result["complete_decisions"],0)
        self.assertEqual(result["complete_fraction"],0)

class BrokerNormalizationTests(unittest.TestCase):
    def test_rejects_backdated_manifest_and_row_evidence(self):
        decision="2026-11-20T17:00:00+05:45"
        session="2026-11-19"
        manifest=dict(status="verified",source_id="manifest",available_at=decision,
                      symbol="AAA",session=session,coverage_complete=True)
        row=dict(status="verified",source_id="broker",available_at="2026-11-18T17:00:00+05:45",
                 observed_at="2026-11-18T16:00:00+05:45",symbol="AAA",session=session,
                 broker_id="1",buy_turnover=100,sell_turnover=0)
        with self.assertRaisesRegex(ValueError,"broker_evidence_predates_session"):
            normalize_broker_day(symbol="AAA",session=session,rows=[row],cohort=["1"],
                                 manifest=manifest,decision_time=decision)

    def test_rejects_manifest_available_before_session(self):
        decision="2026-11-20T17:00:00+05:45"
        session="2026-11-19"
        manifest=dict(status="verified",source_id="manifest",available_at="2026-11-18T17:00:00+05:45",
                      symbol="AAA",session=session,coverage_complete=True)
        with self.assertRaisesRegex(ValueError,"broker_manifest_predates_session"):
            normalize_broker_day(symbol="AAA",session=session,rows=[],cohort=["1"],
                                 manifest=manifest,decision_time=decision)

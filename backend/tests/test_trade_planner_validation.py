import unittest
from unittest.mock import patch
from datetime import date,timedelta
from app.trade_planner_validation import bind_history,evaluate_folds

def fixture(n=12):
    rows=[{"date":(date(2025,1,1)+timedelta(days=i)).isoformat(),
           "open":100,"high":102,"low":99,"close":101,"volume":1000}
          for i in range(n)]
    records={}
    for r in rows:
        d=r["date"]
        records[("TEST",d)]={"security_id":"1","source_id":"fixture",
             "source_payload_sha256":"a"*64,"evidence_id":d,
             "available_at":d+"T18:00:00+05:45",
             "price_basis_status":"verified_adjusted",
             "corporate_action_evidence_id":"ca","session_evidence_id":"s",
             "lifecycle_evidence_id":"l"}
    return rows,records

class ValidationTests(unittest.TestCase):
    @patch("app.trade_planner_validation.assess",return_value=[])
    @patch("app.trade_planner_validation.calendar_as_of")
    def test_binding_and_calendar(self,calendar,assess):
        rows,records=fixture()
        calendar.side_effect=lambda records,day,cutoff,first:[date.fromisoformat(r["date"]) for r in rows if r["date"]<=day.isoformat()]
        a=bind_history("TEST",rows,reviewed=records,calendar_records=[])
        self.assertEqual(a["row_count"],12)
        self.assertEqual(len(a["dataset_sha256"]),64)
        self.assertEqual(assess.call_count,12)
        self.assertFalse(a["production_eligible"])
        rows[0]["volume"]=1001
        b=bind_history("TEST",rows,reviewed=records,calendar_records=[])
        self.assertNotEqual(a["dataset_sha256"],b["dataset_sha256"])
        calendar.return_value=None
        calendar.side_effect=None
        with self.assertRaises(ValueError):
            bind_history("TEST",rows,reviewed=records,calendar_records=[])

    @patch("app.trade_planner_validation.assess",return_value=["future"])
    def test_late_row_rejected(self,assess):
        rows,records=fixture()
        with self.assertRaisesRegex(ValueError,"future"):
            bind_history("TEST",rows,reviewed=records,calendar_records=[])

    @patch("app.trade_planner_validation.bind_history",return_value={"dataset_sha256":"fixture"})
    @patch("app.trade_planner_validation.run_batch",return_value={"reports":[]})
    def test_fold_input_isolation(self,batch,binding):
        rows,records=fixture()
        r=evaluate_folds("TEST",rows,reviewed=records,calendar_records=[],
           combinations=["fixture"],permissions_by_decision={},quantity=10,
           pending_sessions=2,horizon="t_plus_2",max_holding_sessions=3,
           train=4,test=3,embargo=1)
        self.assertEqual(len(r["folds"]),2)
        self.assertIsNone(r["winner"])
        for call in batch.call_args_list:
            supplied=call.args[0]
            decisions=call.kwargs["decision_dates"]
            self.assertEqual(supplied[-1]["date"],decisions[-1])
        self.assertFalse(r["production_eligible"])

    def test_horizon_validation(self):
        rows,records=fixture()
        with self.assertRaises(ValueError):
            evaluate_folds("TEST",rows,reviewed=records,calendar_records=[],
               combinations=["fixture"],permissions_by_decision={},quantity=10,
               pending_sessions=2,horizon="swing",max_holding_sessions=2,
               train=4,test=3,embargo=1)

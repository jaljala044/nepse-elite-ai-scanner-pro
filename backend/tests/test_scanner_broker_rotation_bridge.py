import unittest
from unittest.mock import patch
from app.scanner_broker_rotation_bridge import sector_rotation, freeze_pattern
class RotationTests(unittest.TestCase):
    def test_rotation(self):
        t="2026-11-19T17:00:00+05:45"
        m=dict(symbol="API",sector="Hydro Power",status="verified",source_id="synthetic",available_at="2026-11-16T17:00:00+05:45")
        rows=[dict(symbol="API",session=d,broker_ids=[1],coverage_complete=True,status="verified",source_id="synthetic",available_at=d+"T16:00:00+05:45",buy_turnover=b,sell_turnover=s) for d,b,s in [("2026-11-17",20,100),("2026-11-18",100,20)]]
        args=dict(memberships=[m],previous_sessions=["2026-11-17"],current_sessions=["2026-11-18"],cohort=[1],decision_time=t)
        self.assertEqual(sector_rotation(records=rows,**args)["sectors"][0]["current_net"],"80")
        self.assertEqual(sector_rotation(records=rows[:1],**args)["status"],"UNKNOWN")

    def test_incomplete_normalized_record_is_missing_not_a_validation_error(self):
        t="2026-11-19T17:00:00+05:45"
        m=dict(symbol="API",sector="Hydro Power",status="verified",source_id="synthetic",
               available_at="2026-11-16T17:00:00+05:45")
        rows=[
            dict(symbol="API",session="2026-11-17",broker_ids=[1],coverage_complete=True,
                 status="verified",source_id="synthetic",available_at="2026-11-17T16:00:00+05:45",
                 buy_turnover=20,sell_turnover=100),
            dict(symbol="API",session="2026-11-18",broker_ids=[1],coverage_complete=False,
                 status="unknown",source_id="synthetic",available_at="2026-11-18T16:00:00+05:45"),
            dict(symbol="API",session="2026-11-18",broker_ids=[1],coverage_complete=True,
                 status="verified",source_id="synthetic",available_at="2026-11-18T16:00:00+05:45",
                 buy_turnover=100,sell_turnover=20),
        ]
        args=dict(memberships=[m],previous_sessions=["2026-11-17"],current_sessions=["2026-11-18"],
                  cohort=[1],decision_time=t)
        self.assertEqual(sector_rotation(records=rows,**args)["status"],"RESEARCH")

    def test_boolean_broker_id_is_rejected(self):
        t="2026-11-19T17:00:00+05:45"
        m=dict(symbol="API",sector="Hydro Power",status="verified",source_id="synthetic",
               available_at="2026-11-16T17:00:00+05:45")
        row=dict(symbol="API",session="2026-11-17",broker_ids=[True],coverage_complete=True,
                 status="verified",source_id="synthetic",available_at="2026-11-17T16:00:00+05:45",
                 buy_turnover=20,sell_turnover=100)
        args=dict(memberships=[m],previous_sessions=["2026-11-17"],current_sessions=["2026-11-18"],
                  cohort=[True],decision_time=t)
        with self.assertRaisesRegex(ValueError,"invalid_cohort"):
            sector_rotation(records=[row],**args)

    def test_stale_accumulation_flag_is_not_frozen_after_zero_final_session(self):
        history={"missing_sessions":[],"selection_source":"selection",
                 "histories":[{"symbol":"API","broker_numbers":[1],"observations":[
                     {"date":"2026-11-17","flags":["ACCUMULATION_PATTERN"]}]}]}
        with patch("app.scanner_broker_rotation_bridge.review_cohort",return_value=history):
            result=freeze_pattern(cohort_inputs={"sessions":["2026-11-17","2026-11-18"],
                                                  "decision_time":"2026-11-19T17:00:00+05:45"})
        self.assertEqual(result,[])

    def test_rotation_calendar_uses_nepal_local_assessment_date(self):
        decision="2026-11-20T00:30:00+05:45"
        m=dict(symbol="API",sector="Hydro Power",status="verified",source_id="synthetic",
               available_at="2026-11-17T16:00:00+05:45")
        rows=[
            dict(symbol="API",session="2026-11-18",broker_ids=[1],coverage_complete=True,
                 status="verified",source_id="synthetic",available_at="2026-11-18T16:00:00+05:45",
                 buy_turnover=20,sell_turnover=100),
            dict(symbol="API",session="2026-11-20",broker_ids=[1],coverage_complete=True,
                 status="verified",source_id="synthetic",available_at="2026-11-20T00:15:00+05:45",
                 buy_turnover=100,sell_turnover=20),
        ]
        args=dict(memberships=[m],previous_sessions=["2026-11-18"],current_sessions=["2026-11-20"],
                  cohort=[1],decision_time=decision)
        self.assertEqual(sector_rotation(records=rows,**args)["status"],"RESEARCH")

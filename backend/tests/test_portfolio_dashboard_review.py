import unittest
from datetime import date,timedelta
from copy import deepcopy
from app.portfolio_dashboard_review import portfolio_dashboard_review
from app.personalized_exit_review import review_personalized_exit

class PortfolioDashboardTests(unittest.TestCase):
    def setUp(self):
        day="2024-05-02"
        now=day+"T17:00:00+05:45"
        def evidence(**kw):
            return dict(status="verified",source_id="synthetic",available_at=now,as_of_session=day,**kw)
        self.args=dict(
            holding=evidence(symbol="AAA",quantity=100,settled_quantity=60,average_cost=90,basis_id="B",horizon="swing",stop=105),
            quote=evidence(symbol="AAA",basis_id="B",close=100,observed_at=now),
            snapshot=evidence(available_cash=10000,peak_equity=20000,positions=[
                evidence(symbol="AAA",sector="Hydro",quantity=100,mark=100,stop=105,basis_id="B")]),
            limits=dict(max_position_pct=.8,max_sector_pct=.8,risk_per_trade_pct=.05,max_drawdown_pct=.2),
            distribution=evidence(symbol="AAA",action="NO_CONFLUENCE_OBSERVED"),
            market=evidence(regime="bull"),sector=evidence(sector="Hydro",classification="Leading"),
            assessment_time=now,reduction_fraction=.3)
    def test_stop_precedence_and_settled_cap(self):
        result=portfolio_dashboard_review(**self.args)
        self.assertEqual(result["action"],"EXIT_REVIEW")
        self.assertEqual(result["adaptive_review"]["settled_share_capped_quantity"],60)
        self.assertFalse(result["execution_eligible"])
    def test_zero_settled_quantity_returns_zero_sale_review(self):
        args=deepcopy(self.args)
        args["holding"]["settled_quantity"]=0
        result=portfolio_dashboard_review(**args)
        self.assertEqual(result["adaptive_review"]["settled_share_capped_quantity"],0)
        self.assertEqual(result["adaptive_review"]["unavailable_quantity"],100)
        self.assertIsNone(result["adaptive_review"]["cost_scenario"])

    def test_mismatch(self):
        args=deepcopy(self.args)
        args["quote"]["close"]=101
        with self.assertRaisesRegex(ValueError,"holding_snapshot_mismatch"):
            portfolio_dashboard_review(**args)
    def test_unknown_distribution(self):
        args=deepcopy(self.args)
        args["holding"]["stop"]=95
        args["snapshot"]["positions"][0]["stop"]=95
        args["distribution"]["action"]="UNKNOWN"
        self.assertEqual(portfolio_dashboard_review(**args)["action"],"UNKNOWN")

    def trailing_inputs(self):
        dates=[(date(2024,4,12)+timedelta(days=i)).isoformat() for i in range(21)]
        now=self.args["assessment_time"]
        evidence=dict(status="verified",source_id="synthetic",available_at=now,
                      price_basis="corporate_action_reviewed",basis_id="B")
        rows=[dict(evidence,symbol="AAA",date=d,open=100,high=101,low=99,close=100,volume=1000)
              for d in dates]
        benchmark=[dict(evidence,symbol="NEPSE",date=d,open=100,high=101,low=99,close=100,volume=1000)
                   for d in dates]
        return dict(rows=rows,benchmark_rows=benchmark,sessions=dates,
                    original_quantity=100,remaining_quantity=100,previous_stop=105,
                    targets=[110,120,130],cumulative_fractions=[.25,.5,1],horizon="swing")

    def test_trailing_quantity_uses_normalized_holding_quantity(self):
        args=deepcopy(self.args)
        args["holding"]["quantity"]="100"
        args["trailing_inputs"]=self.trailing_inputs()
        result=portfolio_dashboard_review(**args)
        self.assertIsNotNone(result["trailing_review"])

    def test_trailing_evidence_must_match_holding_basis_and_quote_session(self):
        args=deepcopy(self.args)
        trailing=self.trailing_inputs()
        trailing["rows"][-1]["basis_id"]="OTHER"
        args["trailing_inputs"]=trailing
        with self.assertRaisesRegex(ValueError,"trailing_evidence_basis_or_session_mismatch"):
            portfolio_dashboard_review(**args)

    def test_trailing_evidence_must_match_quote_session(self):
        args=deepcopy(self.args)
        trailing=self.trailing_inputs()
        trailing["rows"][-1]["date"]="2024-05-01"
        trailing["sessions"][-1]="2024-05-01"
        args["trailing_inputs"]=trailing
        with self.assertRaisesRegex(ValueError,"trailing_evidence_basis_or_session_mismatch"):
            portfolio_dashboard_review(**args)

    def test_http_dashboard_contract(self):
        from fastapi.testclient import TestClient
        from app.main import app
        client=TestClient(app)
        response=client.post("/v1/research/portfolio/dashboard",json=self.args)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()["action"],"EXIT_REVIEW")
        self.assertFalse(response.json()["production_eligible"])
    def test_http_invalid_evidence(self):
        from fastapi.testclient import TestClient
        from app.main import app
        args=deepcopy(self.args)
        args["quote"]["available_at"]="2024-05-03T17:00:00+05:45"
        response=TestClient(app).post("/v1/research/portfolio/dashboard",json=args)
        self.assertEqual(response.status_code,422,response.text)
    def test_http_missing_required_field(self):
        from fastapi.testclient import TestClient
        from app.main import app
        args=deepcopy(self.args)
        del args["holding"]
        self.assertEqual(TestClient(app).post("/v1/research/portfolio/dashboard",json=args).status_code,422)

    def test_personalized_exit_freshness_uses_nepal_local_date(self):
        args=deepcopy(self.args)
        args["assessment_time"]="2024-05-02T20:00:00Z"
        args["quote"]["observed_at"]="2024-05-02T15:00:00Z"
        args["quote"]["available_at"]="2024-05-02T15:30:00Z"
        result=review_personalized_exit(holding=args["holding"],quote=args["quote"],
                                        assessment_time=args["assessment_time"])
        self.assertEqual(result["action"],"UNKNOWN")
        self.assertIn("quote_not_same_day",result["reasons"])

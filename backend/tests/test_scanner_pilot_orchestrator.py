import unittest
from unittest.mock import patch
from app.scanner_pilot_orchestrator import run_pilot
class OrchestratorTests(unittest.TestCase):
    @patch("app.scanner_pilot_orchestrator.pilot_inputs")
    @patch("app.scanner_pilot_orchestrator.run_six_scanners")
    def test_block(self,run,gate):
        gate.return_value={"coverage":{"T+2":{"date_coverage_complete":False,"action_basis_verified":False}}}
        r=run_pilot(inputs={},calendar_evidence={},feature_inputs={},horizon="T+2")
        self.assertEqual(len(r["reviews"]),6)
        run.assert_not_called()
    @patch("app.scanner_pilot_orchestrator.pilot_inputs")
    @patch("app.scanner_pilot_orchestrator.run_six_scanners")
    def test_dispatch(self,run,gate):
        gate.return_value={"coverage":{"T+2":{"date_coverage_complete":True,"action_basis_verified":True,"required":21}}}
        run.return_value={"status":"RESEARCH"}
        sessions=["2025-01-%02d" % d for d in range(1,23)]
        required=sessions[-21:]
        inputs=dict(symbol="API",sessions=sessions,
            stocks=[dict(symbol="API",date=d) for d in required],
            benchmark=[dict(symbol="NEPSE",date=d) for d in required],
            brokers=[dict(symbol="API",date=d) for d in required[-5:]],decision_time="t")
        r=run_pilot(inputs=inputs,calendar_evidence={},feature_inputs={},horizon="T+2")
        run.assert_called_once()
        self.assertEqual(run.call_args.kwargs["sessions"],required)
        self.assertEqual([x["date"] for x in run.call_args.kwargs["rows"]],required)
        self.assertFalse(r["backtest_eligible"])

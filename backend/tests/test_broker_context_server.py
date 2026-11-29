import json
import unittest
from unittest.mock import patch
from datetime import date
from pathlib import Path
from pydantic import ValidationError
from app.main import BrokerContextRequest,broker_context_research
from app.broker_context_server import server_context

class BrokerContextServerTests(unittest.TestCase):
    def setUp(self):
        self.days=["2026-04-"+str(x) for x in range(20,25)]
        self.ts="2026-04-24T18:00:00+05:45"
        self.request=dict(snapshot={},prices=[],memberships=[],sector_prices=[],decision_time=self.ts,expected_sessions=self.days)
    def test_client_cannot_override_quarantine(self):
        with self.assertRaises(ValidationError):
            BrokerContextRequest(**self.request,quarantine_keys=[])
    def test_missing_calendar_blocks_calculation(self):
        with patch("app.broker_context_server.load_calendar",return_value={}),patch("app.broker_context_server.build_context") as calc:
            result=broker_context_research(BrokerContextRequest(**self.request))
            self.assertEqual(result["reason"],"trusted_calendar_candidate_missing")
            calc.assert_not_called()
    def test_server_calendar_and_registry(self):
        rows={date.fromisoformat(d):{"scope":"market_wide","verified_at_utc":"2026-04-24T00:00:00Z","status":"verified_open"} for d in self.days}
        with patch("app.broker_context_server.load_calendar",return_value=rows),patch("app.broker_context_server.build_context",return_value={"production_eligible":False}) as calc:
            broker_context_research(BrokerContextRequest(**self.request))
            registry = json.loads(
                (Path(__file__).resolve().parents[2]
                 / "data/reference/p443_equity_quarantine.json").read_text())
            self.assertEqual(len(calc.call_args.kwargs["quarantine_keys"]),
                             registry["record_count"])
            self.assertEqual(calc.call_args.kwargs["expected_sessions"],self.days)
            with self.assertRaises(ValueError):
                server_context({},[],[],[],decision_time=self.ts,expected_sessions=[self.days[0],self.days[-1]])
    def test_project_accepted_calendar_is_not_exchange_verified(self):
        days=["2015-06-"+str(x) for x in range(21,26)]
        rows = {date.fromisoformat(d): {"scope": "market_wide",
                "status": "project_accepted_open"} for d in days}
        with patch("app.broker_context_server.load_calendar", return_value=rows), patch(
                "app.broker_context_server.build_context") as calc:
            result = server_context(
                {}, [], [], [], decision_time="2015-06-25T18:00:00+05:45",
                expected_sessions=days,
            )
            calc.assert_not_called()
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["reason"], "calendar_project_accepted_not_exchange_verified")
        self.assertEqual(result["calendar_tier"], "project_accepted_not_exchange_certified")
        self.assertFalse(result["production_eligible"])
        self.assertFalse(result["signals_enabled"])

    def test_missing_quarantine_registry_fails_closed(self):
        with patch("app.broker_context_server.Path.read_text", side_effect=OSError("missing registry")):
            with self.assertRaises(OSError):
                server_context({}, [], [], [], decision_time=self.ts, expected_sessions=self.days)

    def test_late_calendar_blocks(self):
        rows={date.fromisoformat(d):{"scope":"market_wide","verified_at_utc":"2026-04-25T00:00:00Z","status":"verified_open"} for d in self.days}
        with patch("app.broker_context_server.load_calendar",return_value=rows):
            self.assertEqual(broker_context_research(BrokerContextRequest(**self.request))["reason"],"trusted_calendar_incomplete")

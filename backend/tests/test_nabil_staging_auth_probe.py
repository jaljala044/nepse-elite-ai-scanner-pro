import importlib.util
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "qualify_nabil_staging_auth.py"
SPEC = importlib.util.spec_from_file_location("nabil_staging_probe", SCRIPT)
PROBE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROBE)


class NabilStagingAuthProbeTests(unittest.TestCase):
    def test_candidate_identity_unavailable_is_valid_fail_closed_response(self):
        payload = PROBE._safe_payload({"detail": "Candidate identity unavailable"})
        self.assertTrue(PROBE._route_contract("candidate_history", {
            "valid_json": True, "status": 404, "payload": payload
        }))

    def test_intraday_identity_unavailable_is_valid_fail_closed_response(self):
        payload = PROBE._safe_payload({"detail": "Candidate identity unavailable"})
        self.assertTrue(PROBE._route_contract("intraday_chart", {
            "valid_json": True, "status": 404, "payload": payload
        }))

    def test_generic_not_found_does_not_prove_route_exists(self):
        payload = PROBE._safe_payload({"detail": "Not Found"})
        self.assertFalse(PROBE._route_contract("candidate_history", {
            "valid_json": True, "status": 404, "payload": payload
        }))
        self.assertFalse(PROBE._route_contract("intraday_chart", {
            "valid_json": True, "status": 404, "payload": payload
        }))

    def test_daily_chart_unavailable_contract(self):
        payload = PROBE._safe_payload({"symbol": "NABIL", "status": "UNAVAILABLE"})
        self.assertTrue(PROBE._route_contract("daily_chart", {
            "valid_json": True, "status": 404, "payload": payload
        }))

    def test_daily_chart_unavailable_wrong_symbol_is_rejected(self):
        payload = PROBE._safe_payload({"symbol": "OTHER", "status": "UNAVAILABLE"})
        self.assertFalse(PROBE._route_contract("daily_chart", {
            "valid_json": True, "status": 404, "payload": payload
        }))

    def test_candidate_history_positive_requires_research_only(self):
        valid = PROBE._safe_payload({
            "symbol": "NABIL", "status": "ok",
            "research_only": True, "production_eligible": False
        })
        self.assertTrue(PROBE._route_contract("candidate_history", {
            "valid_json": True, "status": 200, "payload": valid
        }))
        forged = PROBE._safe_payload({
            "symbol": "NABIL", "status": "ok",
            "research_only": True, "production_eligible": True
        })
        self.assertFalse(PROBE._route_contract("candidate_history", {
            "valid_json": True, "status": 200, "payload": forged
        }))

    def test_candidate_history_accepts_published_promotion_gate(self):
        valid = PROBE._safe_payload({
            "symbol": "NABIL", "status": "ok",
            "research_only": True, "production_promotion_allowed": False
        })
        self.assertTrue(PROBE._route_contract("candidate_history", {
            "valid_json": True, "status": 200, "payload": valid
        }))
        contradictory = PROBE._safe_payload({
            "symbol": "NABIL", "status": "ok",
            "research_only": True, "production_eligible": True,
            "production_promotion_allowed": False
        })
        self.assertFalse(PROBE._route_contract("candidate_history", {
            "valid_json": True, "status": 200, "payload": contradictory
        }))

    def test_transport_or_server_failure_is_not_accepted_as_route_success(self):
        payload = PROBE._safe_payload({"detail": "internal error"})
        self.assertFalse(PROBE._route_contract("candidate_history", {
            "valid_json": True, "status": 500, "payload": payload
        }))
        self.assertFalse(PROBE._route_contract("candidate_history", {
            "valid_json": False, "status": 200, "payload": {}
        }))


if __name__ == "__main__":
    unittest.main()

import importlib.util
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "qualify_nabil_staging_auth.py"
SPEC = importlib.util.spec_from_file_location("nabil_staging_probe", SCRIPT)
PROBE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROBE)


class NabilStagingAuthProbeTests(unittest.TestCase):
    def test_route_specific_identity_unavailable_is_accepted(self):
        payload = PROBE._safe_payload({"detail": "Candidate identity unavailable"})
        self.assertTrue(PROBE._route_contract("candidate_history", {
            "valid_json": True, "json_content_type": True, "status": 404,
            "payload": payload
        }))

    def test_generic_not_found_does_not_prove_route_exists(self):
        payload = PROBE._safe_payload({"detail": "Not Found"})
        self.assertFalse(PROBE._route_contract("candidate_history", {
            "valid_json": True, "json_content_type": True, "status": 404,
            "payload": payload
        }))

    def test_intraday_identity_source_unavailable_is_accepted(self):
        payload = PROBE._safe_payload({"detail": "Candidate identity source unavailable"})
        self.assertTrue(PROBE._route_contract("intraday_chart", {
            "valid_json": True, "json_content_type": True, "status": 503,
            "payload": payload
        }))

    def test_malformed_status_type_is_rejected_without_exception(self):
        payload = PROBE._safe_payload({"symbol": "NABIL", "status": []})
        self.assertNotIn("status", payload)
        self.assertFalse(PROBE._route_contract("candidate_history", {
            "valid_json": True, "json_content_type": True, "status": 200,
            "payload": payload
        }))


if __name__ == "__main__":
    unittest.main()

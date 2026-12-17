"""Synthetic-only regression tests for the IDPAT trust boundary."""
import hashlib
import json
import os
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.idpat_readiness_api import router
from app.idpat_deployment_readiness import load_deployment_idpat_gate_readiness
from app.idpat_trusted_gate_bridge import derive_idpat_gates_from_trusted_store
import test_idpat_trusted_gate_bridge as fixture_module
from test_idpat_trusted_gate_bridge import CUTOFF_DATE, CUTOFF_TIME, artifact_payload


class TrustBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture_module.IDPATTrustedGateBridgeTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.registry = self.fixture.registry
        self.root = self.fixture.root

    def payload(self, module, raw):
        (self.root / (module + ".json")).write_bytes(raw)
        self.registry[module]["payload_sha256"] = hashlib.sha256(raw).hexdigest()

    def result(self):
        return derive_idpat_gates_from_trusted_store(
            self.fixture.store, decision_date=CUTOFF_DATE, decision_time=CUTOFF_TIME)

    def test_forged_metadata_even_when_pinned(self):
        payload = artifact_payload("market_health")
        payload["source_id"] = "FORGED"
        self.payload("market_health", json.dumps(payload).encode())
        result = self.result()
        self.assertNotIn("market", result["gate_evidence"])
        self.assertEqual(result["artifact_rejections"]["market"]["market_health"], "reserved_artifact_field")

    def test_gate_field_cannot_be_supplied_by_wrong_artifact(self):
        self.payload("index_intelligence", b"{}")
        payload = artifact_payload("market_health")
        payload["index_integrity_status"] = "passed"
        self.payload("market_health", json.dumps(payload).encode())
        self.assertNotIn("market", self.result()["gate_evidence"])

    def test_boolean_integer_aliases_do_not_pass(self):
        payload = artifact_payload("source_quality")
        payload["unresolved_conflict_count"] = False
        self.payload("source_quality", json.dumps(payload).encode())
        self.assertNotIn("source_quality", self.result()["gate_evidence"])
        payload = artifact_payload("market_health")
        payload["market_summary_finality_verified"] = 1
        self.payload("market_health", json.dumps(payload).encode())
        self.assertNotIn("market", self.result()["gate_evidence"])

    def test_stale_and_unverified_artifacts(self):
        self.registry["market_health"]["as_of_date"] = "2026-11-01"
        self.registry["broker_profiles"]["source_validation_status"] = "unverified"
        result = self.result()
        self.assertNotIn("market", result["gate_evidence"])
        self.assertNotIn("broker", result["gate_evidence"])
        self.assertFalse(result["production_enabled"])

    def test_duplicate_keys_and_nonfinite_payloads(self):
        self.payload("market_health", b'{"calendar_status":"invalid","calendar_status":"verified","market_summary_finality_verified":true}')
        self.payload("sector_rotation", b'{"membership_status":"verified","sector_data_status":"verified","price_coverage_ratio":NaN}')
        result = self.result()
        self.assertNotIn("market", result["gate_evidence"])
        self.assertNotIn("sector", result["gate_evidence"])

    def test_calendar_conflict_blocks_bundle(self):
        self.registry["source_quality"]["session_calendar_id"] = "different"
        result = self.result()
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["gate_evidence"], {})

    def test_missing_file_does_not_leak_path(self):
        (self.root / "market_health.json").unlink()
        result = self.result()
        self.assertNotIn(str(self.root), json.dumps(result))
        self.assertNotIn("market", result["gate_evidence"])

    def test_registry_duplicates_fail_closed(self):
        raw = b'{"market_health":{},"market_health":{}}'
        path = self.root / "registry.json"
        path.write_bytes(raw)
        result = load_deployment_idpat_gate_readiness(
            decision_date=CUTOFF_DATE, decision_time=CUTOFF_TIME, environ={
                "NEPSE_TRUSTED_ARTIFACT_ROOT": str(self.root),
                "NEPSE_TRUSTED_ARTIFACT_REGISTRY": str(path),
                "NEPSE_TRUSTED_ARTIFACT_REGISTRY_SHA256": hashlib.sha256(raw).hexdigest(),
            })
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["reason"], "duplicate_json_key")

    def test_cutoff_date_mismatch_and_future(self):
        for day, cutoff in [(CUTOFF_DATE, "2026-11-28T16:00:00+05:45"),
                            ("2099-01-01", "2099-01-01T16:00:00+05:45")]:
            with self.subTest(cutoff=cutoff), self.assertRaises(ValueError):
                load_deployment_idpat_gate_readiness(decision_date=day, decision_time=cutoff, environ={})

    def test_api_auth_and_no_client_attestations(self):
        app = FastAPI()
        app.include_router(router)
        raw = json.dumps(self.registry).encode()
        path = self.root / "registry.json"
        path.write_bytes(raw)
        env = {
            "NEPSE_PROXY_SECRET": "x" * 32,
            "NEPSE_TRUSTED_ARTIFACT_ROOT": str(self.root),
            "NEPSE_TRUSTED_ARTIFACT_REGISTRY": str(path),
            "NEPSE_TRUSTED_ARTIFACT_REGISTRY_SHA256": hashlib.sha256(raw).hexdigest(),
        }
        body = {"decision_date": CUTOFF_DATE, "decision_time": CUTOFF_TIME}
        url = "/v1/research/idpat/gate-readiness"
        headers = {"x-nepse-proxy-secret": "x" * 32, "x-nepse-subject": "synthetic"}
        with patch.dict(os.environ, env, clear=True), TestClient(app) as client:
            self.assertEqual(client.post(url, json=body).status_code, 401)
            self.assertEqual(client.post(url, json=dict(body, gate_evidence={"market": True}), headers=headers).status_code, 422)
            response = client.post(url, json=body, headers=headers)
            self.assertEqual(response.status_code, 200)
            result = response.json()
            self.assertEqual(result["status"], "ready_for_research_review")
            self.assertFalse(result["production_enabled"])
            self.assertFalse(result["symbol_qualified"])
            self.assertTrue(result["research_only"])
            (self.root / "market_health.json").write_bytes(b"{}")
            self.assertEqual(client.post(url, json=body, headers=headers).json()["status"], "blocked")


if __name__ == "__main__":
    unittest.main()

"""Synthetic-only regression tests for the IDPAT trust boundary."""
import hashlib
import json
import os
import unittest
from unittest.mock import patch, Mock
from threading import Event, Thread

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.idpat_readiness_api import router
from app import idpat_readiness_api as readiness_api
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

    def test_rejected_gate_calendar_does_not_poison_verified_gates(self):
        self.registry["source_quality"]["session_calendar_id"] = "different"
        for bad in ({"source_id": "FORGED"}, {"raw_hashes_verified": False}):
            with self.subTest(bad=bad):
                self.payload("source_quality", json.dumps(dict(artifact_payload("source_quality"), **bad)).encode())
                result = self.result()
                self.assertEqual(result["status"], "blocked")
                self.assertEqual(set(result["gate_evidence"]), set(result["gates"]) - {"source_quality"})
                self.assertIn("market", result["lineage"])
                self.assertFalse(result["production_enabled"])

    def test_payload_calendar_must_match_registry(self):
        payload = artifact_payload("market_health")
        payload["session_calendar_id"] = self.registry["market_health"]["session_calendar_id"]
        self.payload("market_health", json.dumps(payload).encode())
        self.assertEqual(self.result()["status"], "ready_for_research_review")
        payload["session_calendar_id"] = "different-calendar"
        self.payload("market_health", json.dumps(payload).encode())
        result = self.result()
        self.assertNotIn("market", result["gate_evidence"])
        self.assertIn("broker", result["gate_evidence"])
        self.assertEqual(result["artifact_rejections"]["market"]["market_health"], "artifact_calendar_metadata_conflict")

    def test_conflict_diagnostic_does_not_disclose_payload_key(self):
        secret_key = "private_fixture_field"
        for module, value in (("market_health", 1), ("index_intelligence", 2)):
            payload = dict(artifact_payload(module), **{secret_key: value})
            self.payload(module, json.dumps(payload).encode())
        result = self.result()
        self.assertNotIn(secret_key, json.dumps(result))
        self.assertEqual(result["artifact_rejections"]["market"]["index_intelligence"], "conflicting_artifact_field")
        self.assertNotIn("market", result["gate_evidence"])

    def test_numeric_overflow_in_unused_payload_field_is_rejected(self):
        for literal in ("1e400", "-1e400"):
            with self.subTest(literal=literal):
                raw = json.dumps(artifact_payload("market_health"))[:-1] + ', "extra": ' + literal + '}'
                self.payload("market_health", raw.encode())
                self.assertNotIn("market", self.result()["gate_evidence"])
        raw = json.dumps(dict(artifact_payload("market_health"), extra=1e300)).encode()
        self.payload("market_health", raw)
        self.assertEqual(self.result()["status"], "ready_for_research_review")

    def deployment_result(self, raw, cutoff=CUTOFF_TIME):
        path = self.root / "registry.json"
        path.write_bytes(raw)
        return load_deployment_idpat_gate_readiness(
            decision_date=CUTOFF_DATE, decision_time=cutoff, environ={
                "NEPSE_TRUSTED_ARTIFACT_ROOT": str(self.root),
                "NEPSE_TRUSTED_ARTIFACT_REGISTRY": str(path),
                "NEPSE_TRUSTED_ARTIFACT_REGISTRY_SHA256": hashlib.sha256(raw).hexdigest(),
            })

    def test_numeric_overflow_in_registry_is_rejected(self):
        raw = json.dumps(self.registry)[:-1] + ', "extra": 1e400}'
        result = self.deployment_result(raw.encode())
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["reason"], "nonfinite_json_constant")
        self.assertFalse(result["deployment_configured"])

    def test_early_nepal_cutoff_accepts_prior_day_artifacts_and_blocks_late(self):
        for entry in self.registry.values():
            entry["as_of_date"] = "2026-11-26"
            entry["available_at"] = "2026-11-26T15:00:00+05:45"
        for cutoff in ("2026-11-27T01:00:00+05:45", "2026-11-26T19:15:00Z"):
            with self.subTest(cutoff=cutoff):
                result = self.deployment_result(json.dumps(self.registry).encode(), cutoff)
                self.assertTrue(result["deployment_configured"])
                self.assertEqual(result["status"], "ready_for_research_review")
                self.assertFalse(result["production_enabled"])
        self.registry["market_health"]["available_at"] = "2026-11-27T01:01:00+05:45"
        result = self.deployment_result(json.dumps(self.registry).encode(), "2026-11-27T01:00:00+05:45")
        self.assertTrue(result["deployment_configured"])
        self.assertNotIn("market", result["gate_evidence"])

    def test_extreme_cutoff_rejected_as_value_error(self):
        with self.assertRaisesRegex(ValueError, "decision_time_out_of_range"):
            load_deployment_idpat_gate_readiness(
                decision_date="9999-12-31", decision_time="9999-12-31T23:59:59Z", environ={})

    def test_deep_payload_is_gate_local_and_registry_is_blocked(self):
        nested = "[" * 1500 + "0" + "]" * 1500
        raw = json.dumps(artifact_payload("market_health"))[:-1] + ', "extra": ' + nested + '}'
        self.payload("market_health", raw.encode())
        result = self.result()
        self.assertEqual(result["status"], "blocked")
        self.assertNotIn("market", result["gate_evidence"])
        self.assertIn("sector", result["gate_evidence"])
        registry = json.dumps(self.registry)[:-1] + ', "extra": ' + nested + '}'
        result = self.deployment_result(registry.encode())
        self.assertEqual(result["reason"], "payload_nesting_too_deep")
        self.assertFalse(result["deployment_configured"])

    def test_pinned_gate_ratio_types(self):
        for gate, module, field in (
            ("sector", "sector_rotation", "price_coverage_ratio"),
            ("broker", "broker_profiles", "verified_amount_coverage"),
            ("liquidity", "ohlcv_quality", "per_security_coverage_ratio"),
        ):
            for value, verified in (("0.99", False), (True, False),
                                    (None, False), (0.99, True), (1, True)):
                with self.subTest(gate=gate, value=value):
                    payload = dict(artifact_payload(module), **{field: value})
                    self.payload(module, json.dumps(payload).encode())
                    result = self.result()
                    self.assertEqual(gate in result["gate_evidence"], verified)
                    self.assertIn("market", result["gate_evidence"])
                    self.assertFalse(result["production_enabled"])
                    if not verified:
                        self.assertEqual(result["artifact_rejections"][gate][module],
                                         "gate_ratio_type_invalid")
            self.payload(module, json.dumps(artifact_payload(module)).encode())

    def test_exact_coverage_thresholds_do_not_round_across_bounds(self):
        for literal, verified in (("0.97999999999999999", False), ("0.98", True),
                                  ("0.98000000000000001", True), ("1.00000000000000001", False)):
            with self.subTest(literal=literal):
                raw = json.dumps(artifact_payload("sector_rotation")).replace("0.99", literal)
                self.payload("sector_rotation", raw.encode())
                self.assertEqual("sector" in self.result()["gate_evidence"], verified)
        raw = json.dumps(artifact_payload("sector_rotation"))
        self.payload("sector_rotation", raw.encode())
        registry = json.dumps(self.registry).replace('"coverage_ratio": 0.99', '"coverage_ratio": 1.00000000000000001', 1)
        result = self.deployment_result(registry.encode())
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(result["deployment_configured"])

    def test_symlink_loop_blocks_only_dependent_gate(self):
        path = self.root / "market_health.json"
        path.unlink()
        path.symlink_to(path.name)
        result = self.result()
        self.assertEqual(result["status"], "blocked")
        self.assertNotIn("market", result["gate_evidence"])
        self.assertIn("sector", result["gate_evidence"])
        self.assertNotIn(str(self.root), json.dumps(result))

    def test_registry_symlink_loop_blocks_configuration(self):
        path = self.root / "registry.json"
        path.symlink_to(path.name)
        result = load_deployment_idpat_gate_readiness(
            decision_date=CUTOFF_DATE, decision_time=CUTOFF_TIME, environ={
                "NEPSE_TRUSTED_ARTIFACT_ROOT": str(self.root),
                "NEPSE_TRUSTED_ARTIFACT_REGISTRY": str(path),
                "NEPSE_TRUSTED_ARTIFACT_REGISTRY_SHA256": "0" * 64,
            })
        self.assertEqual(result["status"], "blocked")
        self.assertFalse(result["deployment_configured"])
        self.assertNotIn(str(self.root), json.dumps(result))

    def test_readiness_rate_limit_is_shared_and_recovers(self):
        app = FastAPI()
        app.include_router(router)
        url = "/v1/research/idpat/gate-readiness"
        body = {"decision_date": CUTOFF_DATE, "decision_time": CUTOFF_TIME}
        headers = {"x-nepse-proxy-secret": "x" * 32, "x-nepse-subject": "synthetic"}
        clock = Mock(return_value=100)
        budget = readiness_api.ReadinessBudget(limit=2, window=60, clock=clock)
        with patch.dict(os.environ, {"NEPSE_PROXY_SECRET": "x" * 32}, clear=True), \
             patch.object(readiness_api, "_budget", budget), \
             patch.object(readiness_api, "load_deployment_idpat_gate_readiness", return_value={"status": "blocked"}) as loader, \
             TestClient(app) as client:
            self.assertEqual(client.post(url, json=body).status_code, 401)
            self.assertEqual(client.post(url, json=body, headers=headers).status_code, 200)
            self.assertEqual(client.post(url, json=body, headers=dict(headers, **{"x-nepse-subject": "another"})).status_code, 200)
            denied = client.post(url, json=body, headers=headers)
            self.assertEqual(denied.status_code, 429)
            self.assertEqual(denied.headers["Retry-After"], "60")
            self.assertIn("no-store", denied.headers["Cache-Control"])
            self.assertEqual(loader.call_count, 2)
            clock.return_value = 160
            self.assertEqual(client.post(url, json=body, headers=headers).status_code, 200)
            self.assertEqual(loader.call_count, 3)

    def test_readiness_inflight_budget_and_exception_release(self):
        budget = readiness_api.ReadinessBudget(limit=10, window=60)
        app = FastAPI()
        app.include_router(router)
        body = {"decision_date": CUTOFF_DATE, "decision_time": CUTOFF_TIME}
        url = "/v1/research/idpat/gate-readiness"
        headers = {"x-nepse-proxy-secret": "x" * 32, "x-nepse-subject": "synthetic"}
        entered, release = Event(), Event()
        responses = []
        def blocked_loader(**kwargs):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("fixture timed out")
            raise ValueError("fixture failure")
        with patch.dict(os.environ, {"NEPSE_PROXY_SECRET": "x" * 32}, clear=True), \
             patch.object(readiness_api, "_budget", budget), \
             patch.object(readiness_api, "load_deployment_idpat_gate_readiness", side_effect=blocked_loader) as loader, TestClient(app) as client:
            worker = Thread(target=lambda: responses.append(client.post(url, json=body, headers=headers).status_code))
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(client.post(url, json=body, headers=headers).status_code, 429)
                self.assertEqual(loader.call_count, 1)
            finally:
                release.set()
                worker.join(5)
            self.assertEqual(responses, [422])
            loader.side_effect = None
            loader.return_value = {"status": "blocked"}
            self.assertEqual(client.post(url, json=body, headers=headers).status_code, 200)

    def test_oversized_readiness_body_rejected_before_validation(self):
        app = FastAPI()
        app.include_router(router)
        url = "/v1/research/idpat/gate-readiness"
        headers = {"x-nepse-proxy-secret": "x" * 32, "x-nepse-subject": "synthetic",
                   "Content-Type": "application/json"}
        raw = b'{"extra":"' + b"x" * 4096 + b'"}'
        with patch.dict(os.environ, {"NEPSE_PROXY_SECRET": "x" * 32}, clear=True), \
             patch.object(readiness_api, "load_deployment_idpat_gate_readiness") as loader, TestClient(app) as client:
            response = client.post(url, content=raw, headers=headers)
            self.assertEqual(response.status_code, 413)
            self.assertIn("no-store", response.headers["Cache-Control"])
            response = client.post(url, content=(raw[i:i+256] for i in range(0, len(raw), 256)), headers=headers)
            self.assertEqual(response.status_code, 413)
            self.assertEqual(client.post(url, content=raw).status_code, 401)
            loader.assert_not_called()

    def test_payload_nonregular_file_blocks_only_dependent_gate(self):
        path = self.root / "market_health.json"
        path.unlink()
        os.mkfifo(path)
        result = self.result()
        self.assertEqual(result["status"], "blocked")
        self.assertNotIn("market", result["gate_evidence"])
        self.assertIn("sector", result["gate_evidence"])
        self.assertNotIn(str(self.root), json.dumps(result))

    def test_registry_fifo_and_large_file_fail_closed(self):
        path = self.root / "registry.json"
        env = {"NEPSE_TRUSTED_ARTIFACT_ROOT": str(self.root),
               "NEPSE_TRUSTED_ARTIFACT_REGISTRY": str(path),
               "NEPSE_TRUSTED_ARTIFACT_REGISTRY_SHA256": "0" * 64}
        os.mkfifo(path)
        for kind in ("fifo", "oversize"):
            if kind == "oversize":
                path.unlink()
                with path.open("wb") as stream:
                    stream.truncate(1024 * 1024 + 1)
            result = load_deployment_idpat_gate_readiness(
                decision_date=CUTOFF_DATE, decision_time=CUTOFF_TIME, environ=env)
            self.assertEqual(result["status"], "blocked")
            self.assertNotIn(str(self.root), json.dumps(result))

    def test_payload_size_limit(self):
        self.fixture.store.max_payload_bytes = 1024
        self.payload("market_health", b" " * 1025)
        artifacts = self.fixture.store.load(decision_date=CUTOFF_DATE, decision_time=CUTOFF_TIME)
        self.assertEqual(artifacts["market_health"]["rejection_reason"], "artifact_size_limit_exceeded")
        result = self.result()
        self.assertNotIn("market", result["gate_evidence"])
        self.assertEqual(result["artifact_rejections"]["market"]["market_health"],
                         "artifact_not_admitted")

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

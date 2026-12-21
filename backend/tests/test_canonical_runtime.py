"""Runtime integration tests: synthetic only; no release authorization."""
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import canonical_runtime as rt
from app.main import app


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.rel = "datasets/lifecycle_unverified_history/lifecycle_unverified_history.csv"
        self.raw = b"symbol,security_id,trade_date,open,high,low,close,volume,source_id,provenance_ref\nNABIL,131,2025-01-01,100,110,90,105,1000,fixture,fixture\n"
        files = {self.rel: self.raw,
                 "certification/ledger.csv": b"symbol,eligible\nNABIL,BLOCKED\n",
                 "certification/summary.json": b'{"gate_approval":{"authenticated":false}}'}
        for rel, raw in files.items():
            p = self.root / "generation" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(raw)
        hashes = {p: sha(v) for p, v in files.items()}
        self.doc = {"schema": "nepse-release-manifest/2", "schema_version": 1,
                    "kind": "staging_release_bundle", "staging_only": True,
                    "research_only": True, "production_activation": False,
                    "generation_immutable": True, "admitted_records": 0,
                    "bundle_id": "synthetic-runtime", "generation_id": "fixture",
                    "release_id": "fixture",
                    "activation": {"requires_authenticated_release_gate": True,
                                   "self_activation": "FORBIDDEN"},
                    "payload_roots": {"generation": "generation"},
                    "payload_sha256": hashes,
                    "dataset_sha256": sha("".join(f"{p}:{hashes[p]}\n" for p in sorted(hashes)).encode()),
                    "dataset_admission_states": {"lifecycle_unverified_history": "RESEARCH_ONLY"},
                    "files": [{"path": p, "sha256": hashes[p], "bytes": len(raw),
                               "rows": 1, "present": True, "hash_ok": True} for p, raw in files.items()],
                    "record_eligibility": {"eligible_records": 0,
                       "certification_ledger": "certification/ledger.csv",
                       "certification_summary": "certification/summary.json",
                       "certification_ledger_sha256": hashes["certification/ledger.csv"],
                       "certification_summary_sha256": hashes["certification/summary.json"]}}
        self.manifest = self.root / "bundle.json"
        self.manifest.write_text(json.dumps(self.doc))
        self.env = {"NEPSE_CANONICAL_BUNDLE_ROOT": str(self.root),
                    "NEPSE_CANONICAL_BUNDLE_MANIFEST": "bundle.json",
                    "NEPSE_CANONICAL_BUNDLE_SHA256": sha(self.manifest.read_bytes()),
                    "NEPSE_OPERATOR_KEYRING": "",
                    "NEPSE_PROXY_SECRET": "x"*40,
                    "NEPSE_ADMIN_SUBJECTS": "runtime-admin",
                    "NEPSE_DEPLOYMENT_MODE": "private"}
        self.auth = {"x-nepse-proxy-secret": "x"*40, "x-nepse-subject": "runtime-admin"}

    def test_candidate_observations_separate(self):
        with patch.dict(os.environ, self.env):
            result = rt.research_history("NABIL", "131")
            self.assertEqual(result["status"], "RESEARCH_ONLY", result)
            self.assertEqual(result["rows"][0]["close"], "105")
            self.assertFalse(result["certified"])
            self.assertEqual(result["admitted_records"], 0)
            self.assertEqual(rt.research_history("NABIL", "132")["rows"], [])
            self.assertEqual(rt.run_backtest()["reasons"], ["no_eligible_records"])

    def test_missing_partition_is_reported_as_partial_absence(self):
        (self.root / "generation" / self.rel).unlink()
        with patch.dict(os.environ, self.env):
            result = rt.research_history("NABIL", "131")
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertIn("lifecycle_unverified_history",
                      result["missing_partitions"])

    def test_ambiguous_partition_is_blocked_not_treated_as_missing(self):
        second = self.root / "generation2" / self.rel
        second.parent.mkdir(parents=True, exist_ok=True)
        second.write_bytes(self.raw)
        self.doc["payload_roots"]["generation2"] = "generation2"
        self.manifest.write_text(json.dumps(self.doc))
        self.env["NEPSE_CANONICAL_BUNDLE_SHA256"] = sha(
            self.manifest.read_bytes())
        with patch.dict(os.environ, self.env), patch.object(
                rt, "_payload",
                side_effect=rt.RuntimeBlocked("payload_ambiguous:" + self.rel)):
            result = rt.research_history("NABIL", "131")
        self.assertEqual(result["status"], "BLOCKED")
        self.assertTrue(any("payload_ambiguous" in reason
                            for reason in result["reasons"]))

    def test_tamper_and_wrong_pin(self):
        with patch.dict(os.environ, self.env):
            (self.root / "generation" / self.rel).write_bytes(self.raw.replace(b"105", b"106"))
            result = rt.research_history("NABIL", "131")
            self.assertEqual(result["rows"], [])
            self.assertIn("payload_integrity_mismatch", result["reasons"][0])
        with patch.dict(os.environ, {**self.env, "NEPSE_CANONICAL_BUNDLE_SHA256": "0"*64}):
            self.assertEqual(rt.status()["status"], "BLOCKED")

    def test_runtime_api_auth_and_zero_eligible(self):
        with patch.dict(os.environ, self.env), TestClient(app) as client:
            endpoint = "/v1/research/canonical-history/backtest"
            self.assertEqual(client.post(endpoint).status_code, 401)
            other = {**self.auth, "x-nepse-subject": "other"}
            self.assertEqual(client.post(endpoint, headers=other).status_code, 403)
            response = client.post(endpoint, headers=self.auth)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["status"], "BLOCKED_EXTERNAL")
            self.assertFalse(response.json()["production_promotion_allowed"])
            status = client.get("/v1/research/canonical-history/status", headers=self.auth)
            self.assertEqual(status.status_code, 200)
            self.assertEqual(status.json()["declared_eligible_records"], 0)
            self.assertIn("no_eligible_records", status.json()["reasons"])
            self.assertEqual(client.get("/v1/research/candidate-history/NABIL").status_code, 401)
            universe = self.root / "candidate.csv"
            universe.write_text("symbol,security_id\nNABIL,131\n")
            with patch("app.main._UNIVERSE_PATH", universe):
                h = client.get("/v1/research/candidate-history/NABIL", headers=self.auth)
                self.assertEqual(h.status_code, 200)
                self.assertEqual(h.json()["rows"][0]["close"], "105")
                self.assertFalse(h.json()["certified"])
                self.assertEqual(client.get("/v1/research/candidate-history/UNKNOWN", headers=self.auth).status_code, 404)

    def test_no_bundle_no_data(self):
        with patch.dict(os.environ, {"NEPSE_CANONICAL_BUNDLE_ROOT": ""}):
            self.assertEqual(rt.research_history("NABIL", "131")["rows"], [])
            self.assertEqual(rt.run_backtest()["status"], "BLOCKED_EXTERNAL")


if __name__ == "__main__":
    unittest.main()

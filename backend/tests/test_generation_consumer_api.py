"""D2-D10 consumer endpoint acceptance: auth, path confinement, PIT
cutoff, typed persistence, activation, readback and rollback — all
against a synthetic release bundle and an isolated DuckDB.
"""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_canonical_history_consumer import (  # noqa: E402
    build_bundle, _write_keyring, OHLCV, LEDGER)

SECRET = "s" * 40
SUBJECT = "agent9-test"
CUTOFF = datetime.now(timezone.utc).isoformat()

AUTH = {"x-nepse-proxy-secret": SECRET, "x-nepse-subject": SUBJECT}


class TestGenerationConsumerAPI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.db = base / "test_nepse_api.duckdb"
        self.repo = base / "repo"
        self.ext = base / "keys"
        self.kr = _write_keyring(self.ext)
        os.environ["NEPSE_API_DATABASE"] = str(self.db)
        os.environ["NEPSE_PROXY_SECRET"] = SECRET
        os.environ["NEPSE_OPERATOR_KEYRING"] = str(self.kr)
        os.environ.pop("NEPSE_RELEASE_GATE_APPROVAL", None)
        os.environ["NEPSE_CONSUMER_BUNDLE_ROOT"] = str(self.repo)
        # Fresh app import picks up env at request time; import once.
        from fastapi.testclient import TestClient
        from app.main import app
        self.client = TestClient(app)

    def tearDown(self):
        for k in ("NEPSE_API_DATABASE", "NEPSE_PROXY_SECRET",
                  "NEPSE_OPERATOR_KEYRING", "NEPSE_CONSUMER_BUNDLE_ROOT"):
            os.environ.pop(k, None)
        self.tmp.cleanup()

    def _bundle(self, **kw):
        return build_bundle(self.repo, **kw)

    def _import(self, bundle_path, cutoff=CUTOFF, headers=AUTH):
        return self.client.post(
            "/v1/research/consumer/import",
            json={"bundle_json": str(bundle_path),
                  "decision_cutoff": cutoff},
            headers=headers)

    # ---------- D2/D3 auth ----------
    def test_import_requires_auth(self):
        bp = self._bundle()
        r = self._import(bp, headers={})
        self.assertEqual(r.status_code, 401)

    def test_status_requires_auth(self):
        self.assertEqual(
            self.client.get("/v1/research/consumer/status").status_code, 401)
        r = self.client.get("/v1/research/consumer/status", headers=AUTH)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["research_only"])

    def test_data_requires_auth(self):
        r = self.client.get("/v1/research/consumer/data/anygen")
        self.assertEqual(r.status_code, 401)

    # ---------- D4 path confinement ----------
    def test_import_rejects_unconfigured_allowlist(self):
        os.environ.pop("NEPSE_CONSUMER_BUNDLE_ROOT")
        bp = self._bundle()
        r = self._import(bp)
        self.assertEqual(r.status_code, 403)

    def test_import_rejects_path_outside_allowlist(self):
        outside = Path(self.tmp.name) / "outside_repo"
        outside.mkdir()
        bp = build_bundle(outside)
        r = self._import(bp)
        self.assertEqual(r.status_code, 403)

    def test_import_rejects_missing_bundle(self):
        r = self._import(self.repo / "evidence" / "nope.json")
        self.assertEqual(r.status_code, 422)

    # ---------- D10 PIT cutoff ----------
    def test_import_requires_cutoff(self):
        bp = self._bundle()
        r = self.client.post(
            "/v1/research/consumer/import",
            json={"bundle_json": str(bp)}, headers=AUTH)
        self.assertEqual(r.status_code, 422)

    def test_import_rejects_naive_cutoff(self):
        bp = self._bundle()
        r = self._import(bp, cutoff="2026-02-01 00:00:00")
        self.assertEqual(r.status_code, 422)

    def test_import_rejects_future_cutoff(self):
        bp = self._bundle()
        r = self._import(bp, cutoff="2999-01-01T00:00:00+00:00")
        self.assertEqual(r.status_code, 422)

    # ---------- happy path: import -> activate -> read -> rollback ----------
    def test_full_generation_lifecycle(self):
        bp = self._bundle()
        r = self._import(bp)
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["status"], "ADMITTED_FOR_RESEARCH")
        self.assertEqual(body["admitted_records"], 0)
        self.assertFalse(body["production_activation"])
        gen = body["generation_id"]
        rel = body["release_id"]
        self.assertGreater(body["records"], 0)

        # status readback shows the imported generation
        s = self.client.get("/v1/research/consumer/status",
                            headers=AUTH).json()
        states = {g["generation_id"]: g["status"]
                  for g in s["database"]["generation_states"]}
        self.assertEqual(states.get(gen), "imported")

        # data before activation -> not_activated
        d = self.client.get(f"/v1/research/consumer/data/{gen}",
                            headers=AUTH).json()
        self.assertEqual(d["status"], "not_activated")

        # activate
        a = self.client.post("/v1/research/consumer/activate",
                             json={"release_id": rel,
                                   "generation_id": gen},
                             headers=AUTH)
        self.assertEqual(a.status_code, 200, a.text)
        self.assertEqual(a.json()["status"], "activated")

        # typed readback: per-symbol OHLCV rows
        d = self.client.get(f"/v1/research/consumer/data/{gen}",
                            headers=AUTH).json()
        self.assertEqual(d["status"], "ok")
        self.assertIn("AAA", d["symbols"])
        self.assertGreater(d["record_count"], 0)

        ds = self.client.get(
            f"/v1/research/consumer/data/{gen}",
            params={"symbol": "AAA"}, headers=AUTH).json()
        self.assertEqual(ds["status"], "ok")
        self.assertTrue(ds["rows"])
        row = ds["rows"][0]
        for k in ("date", "open", "high", "low", "close", "volume"):
            self.assertIn(k, row)

        # idempotent re-activation
        a2 = self.client.post("/v1/research/consumer/activate",
                              json={"release_id": rel,
                                    "generation_id": gen},
                              headers=AUTH).json()
        self.assertEqual(a2["status"], "already_activated")

        # rollback -> data no longer served
        rb = self.client.post("/v1/research/consumer/rollback",
                              json={"release_id": rel,
                                    "generation_id": gen},
                              headers=AUTH)
        self.assertEqual(rb.status_code, 200, rb.text)
        self.assertEqual(rb.json()["status"], "rolled_back")
        d2 = self.client.get(f"/v1/research/consumer/data/{gen}",
                             headers=AUTH).json()
        self.assertEqual(d2["status"], "not_activated")

        # persisted rows survive rollback (audit preserved)
        import duckdb
        con = duckdb.connect(str(self.db))
        try:
            n = con.execute(
                "SELECT COUNT(*) FROM gen_historical_ohlcv "
                "WHERE generation_id = ?", [gen]).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(n, body["records"])

    def test_duplicate_import_is_idempotent(self):
        bp = self._bundle()
        r1 = self._import(bp)
        self.assertEqual(r1.status_code, 200, r1.text)
        r2 = self._import(bp)
        self.assertEqual(r2.status_code, 200, r2.text)
        self.assertTrue(r2.json()["idempotent"])

    def test_tampered_approval_binding_rejected(self):
        # Approval signed for a different bundle -> D6 binding rejects.
        bp = self._bundle()
        env = __import__("json").loads(bp.read_text())
        from test_canonical_history_consumer import _write_approval
        _write_approval(self.repo, bundle_id="other_bundle",
                        dataset_sha256=env["dataset_sha256"])
        r = self._import(bp)
        self.assertEqual(r.status_code, 422)
        self.assertIn("approval_bundle_binding_mismatch",
                      str(r.json()))


if __name__ == "__main__":
    unittest.main()

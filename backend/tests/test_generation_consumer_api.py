"""D2-D10 consumer endpoint acceptance: dual auth (proxy principal +
operator bearer token), path confinement, PIT cutoff, typed persistence,
activation, readback and rollback — synthetic bundle, isolated DuckDB.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_canonical_history_consumer import (  # noqa: E402
    build_bundle, _write_keyring, TEST_KEY, TEST_KEY_ID)
from app import research_trust as trust  # noqa: E402

SECRET = "s" * 40
SUBJECT = "agent9-test"
CUTOFF = datetime.now(timezone.utc).isoformat()

PROXY = {"x-nepse-proxy-secret": SECRET, "x-nepse-subject": SUBJECT}


def _token(scope):
    return trust.issue_operator_token(TEST_KEY, TEST_KEY_ID, scope,
                                      ttl_seconds=600)


def _headers(scope, proxy=True):
    h = {"Authorization": f"Bearer {_token(scope)}"}
    if proxy:
        h.update(PROXY)
    return h


class TestGenerationConsumerAPI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.db = base / "test_nepse_api.duckdb"
        self.repo = base / "repo"
        self.repo.mkdir(parents=True, exist_ok=True)
        self.ext = base / "keys"
        self.kr = _write_keyring(self.ext)  # release-gate key, never an operator key
        self.operator_kr = self.ext / "operator_keyring.json"
        self.operator_kr.write_text(json.dumps({"keys": [{
            "key_id": TEST_KEY_ID, "key_hex": TEST_KEY.hex(),
            "usage": "operator",
        }]}))
        os.environ["NEPSE_API_DATABASE"] = str(self.db)
        os.environ["NEPSE_PROXY_SECRET"] = SECRET
        os.environ["NEPSE_OPERATOR_KEYRING"] = str(self.operator_kr)
        os.environ["NEPSE_RELEASE_GATE_KEYRING"] = str(self.kr)
        os.environ.pop("NEPSE_RELEASE_GATE_APPROVAL", None)
        os.environ.pop("NEPSE_BUNDLE_SHA256", None)
        os.environ["NEPSE_BUNDLE_ROOT"] = str(self.repo)
        from fastapi.testclient import TestClient
        from app.main import app
        self.client = TestClient(app)

    def tearDown(self):
        for k in ("NEPSE_API_DATABASE", "NEPSE_PROXY_SECRET",
                  "NEPSE_OPERATOR_KEYRING", "NEPSE_RELEASE_GATE_KEYRING",
                  "NEPSE_BUNDLE_ROOT",
                  "NEPSE_BUNDLE_SHA256"):
            os.environ.pop(k, None)
        self.tmp.cleanup()

    def _bundle(self, **kw):
        return build_bundle(self.repo, **kw)

    def _import(self, bundle_path, cutoff=CUTOFF,
                headers=None):
        return self.client.post(
            "/v1/research/consumer/import",
            json={"bundle_json": str(bundle_path),
                  "decision_cutoff": cutoff},
            headers=headers if headers is not None
            else _headers("consumer:import"))

    # ---------- D2/D3 auth ----------
    def test_import_requires_auth(self):
        bp = self._bundle()
        self.assertEqual(self._import(bp, headers={}).status_code, 401)
        # token but no proxy principal -> 401
        self.assertEqual(
            self._import(bp, headers=_headers("consumer:import",
                                              proxy=False)
                         ).status_code, 401)
        # proxy but no token -> 401
        self.assertEqual(self._import(bp, headers=PROXY).status_code, 401)
        # wrong scope -> 401
        self.assertEqual(
            self._import(bp, headers=_headers("consumer:status")
                         ).status_code, 401)

    def test_status_requires_operator_token(self):
        self.assertEqual(
            self.client.get("/v1/research/consumer/status").status_code, 401)
        r = self.client.get(
            "/v1/research/consumer/status",
            headers={"Authorization": "Bearer garbage"})
        self.assertEqual(r.status_code, 401)
        r = self.client.get(
            "/v1/research/consumer/status",
            headers=_headers("consumer:status", proxy=False))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["research_only"])

    def test_data_requires_dual_auth(self):
        self.assertEqual(
            self.client.get("/v1/research/consumer/data/anygen"
                            ).status_code, 401)
        self.assertEqual(
            self.client.get("/v1/research/consumer/data/anygen",
                            headers=_headers("consumer:status",
                                             proxy=False)
                            ).status_code, 401)

    # ---------- D4 path confinement ----------
    def test_import_rejects_unconfigured_root(self):
        os.environ.pop("NEPSE_BUNDLE_ROOT")
        bp = self._bundle()
        r = self._import(bp)
        self.assertEqual(r.status_code, 422)
        self.assertIn("bundle_root_not_configured", r.text)

    def test_import_rejects_path_outside_root(self):
        outside = Path(self.tmp.name) / "outside_repo"
        outside.mkdir()
        bp = build_bundle(outside)
        r = self._import(bp)
        self.assertEqual(r.status_code, 422)
        self.assertIn("bundle_path_escape", r.text)

    def test_import_rejects_traversal(self):
        r = self._import("../../etc/passwd")
        self.assertEqual(r.status_code, 422)

    def test_import_rejects_missing_bundle(self):
        r = self._import(self.repo / "evidence" / "nope.json")
        self.assertEqual(r.status_code, 422)

    # ---------- D10 PIT cutoff ----------
    def test_import_requires_cutoff(self):
        bp = self._bundle()
        r = self.client.post(
            "/v1/research/consumer/import",
            json={"bundle_json": str(bp)},
            headers=_headers("consumer:import"))
        self.assertEqual(r.status_code, 422)
        self.assertIn("decision_cutoff", r.text)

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
        s = self.client.get(
            "/v1/research/consumer/status",
            headers=_headers("consumer:status", proxy=False)).json()
        states = {g["generation_id"]: g["status"]
                  for g in s["database"]["generation_states"]}
        self.assertEqual(states.get(gen), "imported")

        # data before activation -> not_activated
        d = self.client.get(
            f"/v1/research/consumer/data/{gen}",
            headers=_headers("consumer:status")).json()
        self.assertEqual(d["status"], "not_activated")

        # Caller-supplied release identity cannot be paired with another
        # generation, even when the generation_id itself exists.
        mismatch = self.client.post(
            "/v1/research/consumer/activate",
            json={"release_id": rel + "-forged", "generation_id": gen,
                  "decision_cutoff": CUTOFF},
            headers=_headers("consumer:activate"))
        self.assertEqual(mismatch.status_code, 200, mismatch.text)
        self.assertEqual(mismatch.json()["status"], "blocked")
        self.assertEqual(mismatch.json()["reason"],
                         "release_id_generation_mismatch")

        # activate (PIT cutoff required)
        a = self.client.post(
            "/v1/research/consumer/activate",
            json={"release_id": rel, "generation_id": gen,
                  "decision_cutoff": CUTOFF},
            headers=_headers("consumer:activate"))
        self.assertEqual(a.status_code, 200, a.text)
        self.assertEqual(a.json()["status"], "activated")

        # typed readback: per-symbol OHLCV rows
        d = self.client.get(
            f"/v1/research/consumer/data/{gen}",
            headers=_headers("consumer:status")).json()
        self.assertEqual(d["status"], "ok")
        self.assertIn("AAA", d["symbols"])
        self.assertGreater(d["record_count"], 0)

        # Activation cutoff is durable, not only an in-memory cache filter.
        import duckdb
        con = duckdb.connect(str(self.db), read_only=True)
        try:
            persisted_cutoff = con.execute(
                "SELECT decision_cutoff_utc FROM generation_state "
                "WHERE generation_id=?", [gen]).fetchone()[0]
        finally:
            con.close()
        self.assertIsNotNone(persisted_cutoff)
        from app import storage
        storage.GENERATION_DATA.pop(gen, None)
        restarted = self.client.get(
            f"/v1/research/consumer/data/{gen}",
            headers=_headers("consumer:status")).json()
        self.assertEqual(restarted["status"], "ok")
        self.assertEqual(restarted["record_count"], d["record_count"])

        ds = self.client.get(
            f"/v1/research/consumer/data/{gen}",
            params={"symbol": "AAA"},
            headers=_headers("consumer:status")).json()
        self.assertEqual(ds["status"], "ok")
        self.assertTrue(ds["rows"])
        row = ds["rows"][0]
        for k in ("date", "open", "high", "low", "close", "volume"):
            self.assertIn(k, row)

        # idempotent re-activation
        a2 = self.client.post(
            "/v1/research/consumer/activate",
            json={"release_id": rel, "generation_id": gen,
                  "decision_cutoff": CUTOFF},
            headers=_headers("consumer:activate")).json()
        self.assertEqual(a2["status"], "already_activated")

        # A mismatched release identifier cannot roll back this generation.
        mismatch_rb = self.client.post(
            "/v1/research/consumer/rollback",
            json={"release_id": rel + "-forged", "generation_id": gen},
            headers=_headers("consumer:rollback"))
        self.assertEqual(mismatch_rb.status_code, 200, mismatch_rb.text)
        self.assertEqual(mismatch_rb.json()["status"], "blocked")
        self.assertEqual(mismatch_rb.json()["reason"],
                         "release_id_generation_mismatch")

        # rollback -> data no longer served
        rb = self.client.post(
            "/v1/research/consumer/rollback",
            json={"release_id": rel, "generation_id": gen},
            headers=_headers("consumer:rollback"))
        self.assertEqual(rb.status_code, 200, rb.text)
        self.assertEqual(rb.json()["status"], "rolled_back")
        d2 = self.client.get(
            f"/v1/research/consumer/data/{gen}",
            headers=_headers("consumer:status")).json()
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

    def test_import_receipt_proves_typed_rows_and_bundle(self):
        bp = self._bundle()
        r = self._import(bp)
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        from json import loads
        source = loads(bp.read_text())
        self.assertIs(body["typed_readback_verified"], True)
        self.assertEqual(body["readback_release_id"], body["release_id"])
        self.assertEqual(body["readback_generation_id"], body["generation_id"])
        self.assertEqual(body["readback_bundle_id"], source["bundle_id"])
        self.assertEqual(body["readback_count"], body["records"])
        self.assertEqual(body["readback_payload_sha256"], source["dataset_sha256"])
        self.assertRegex(body["readback_rows_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(body["admitted_records"], 0)
        self.assertFalse(body["production_activation"])
        r2 = self._import(bp)
        self.assertEqual(r2.status_code, 200, r2.text)
        self.assertTrue(r2.json()["idempotent"])
        self.assertEqual(r2.json()["quarantined_rows"],
                         r1.json()["quarantined_rows"])
        self.assertEqual(r2.json()["readback_rows_sha256"],
                         body["readback_rows_sha256"])

    def test_idempotent_import_detects_typed_row_tampering(self):
        bp = self._bundle()
        imported = self._import(bp)
        self.assertEqual(imported.status_code, 200, imported.text)
        import duckdb
        con = duckdb.connect(str(self.db))
        try:
            con.execute("""
                UPDATE gen_historical_ohlcv SET close = close + 1
                WHERE generation_id = ?
            """, [imported.json()["generation_id"]])
        finally:
            con.close()
        rejected = self._import(bp)
        self.assertEqual(rejected.status_code, 409, rejected.text)
        self.assertIn("generation_typed_readback_mismatch", rejected.text)

    def test_failed_typed_readback_rolls_back_import(self):
        from unittest.mock import patch
        from app import storage
        bp = self._bundle()
        with patch.object(storage, "_typed_generation_readback",
                          side_effect=ValueError("injected_readback_failure")):
            r = self._import(bp)
        self.assertEqual(r.status_code, 500, r.text)
        import duckdb
        con = duckdb.connect(str(self.db))
        try:
            imports = con.execute(
                "SELECT count(*) FROM generation_imports").fetchone()[0]
            bars = con.execute(
                "SELECT count(*) FROM gen_historical_ohlcv").fetchone()[0]
        finally:
            con.close()
        self.assertEqual(imports, 0)
        self.assertEqual(bars, 0)

    def test_duplicate_import_is_idempotent(self):
        bp = self._bundle()
        r1 = self._import(bp)
        self.assertEqual(r1.status_code, 200, r1.text)
        r2 = self._import(bp)
        self.assertEqual(r2.status_code, 200, r2.text)
        self.assertTrue(r2.json()["idempotent"])

    def test_requested_release_mismatch_never_persists(self):
        from unittest.mock import patch
        bp = self._bundle()
        with patch("app.storage.persist_generation") as persist:
            r = self.client.post(
                "/v1/research/consumer/import",
                json={"bundle_json": str(bp),
                      "release_id": "wrong-release",
                      "decision_cutoff": CUTOFF},
                headers=_headers("consumer:import"))
            self.assertEqual(r.status_code, 422, r.text)
            self.assertIn("Requested release", r.text)
            persist.assert_not_called()

    def test_unexpected_persistence_status_fails_closed(self):
        from unittest.mock import patch
        bp = self._bundle()
        with patch("app.storage.persist_generation",
                   return_value={"status": "partial"}):
            r = self._import(bp)
        self.assertEqual(r.status_code, 500, r.text)
        self.assertIn("Unexpected persistence status", r.text)

    def test_persistence_identity_or_count_mismatch_fails_closed(self):
        from unittest.mock import patch
        bp = self._bundle()
        for field, bad in (("release_id", "other-release"),
                           ("generation_id", "other-generation"),
                           ("records_count", 0),
                           ("records_count", True)):
            def inconsistent(loaded):
                result = {
                    "status": "imported",
                    "release_id": loaded["verdict"]["release_id"],
                    "generation_id": loaded["verdict"]["generation_id"],
                    "records_count": len(loaded["bars"]),
                }
                result[field] = bad
                return result
            with self.subTest(field=field, bad=bad):
                with patch("app.storage.persist_generation",
                           side_effect=inconsistent):
                    r = self._import(bp)
                self.assertEqual(r.status_code, 500, r.text)
                self.assertIn("Persistence result does not match", r.text)

    def test_empty_loaded_bars_never_persist(self):
        from unittest.mock import patch
        bp = self._bundle()
        with patch("app.main.load_certified_ohlcv_bars", return_value={
            "status": "LOADED", "bars": [],
            "verdict": {"release_id": "release",
                        "generation_id": "generation"},
        }), patch("app.storage.persist_generation") as persist:
            r = self._import(bp)
            self.assertEqual(r.status_code, 422, r.text)
            self.assertIn("No verified historical bars", r.text)
            persist.assert_not_called()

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

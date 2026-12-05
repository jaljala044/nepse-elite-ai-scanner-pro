#!/usr/bin/env python3
"""Agent 10 — P0 runtime security remediation acceptance tests.

Originally defect-demonstration tests against Agent 9 PR #566
@bd7eb792; converted to acceptance tests after remediation on
``agent10/p0-runtime-security-audit``. Each case now asserts the SECURE
behavior at the endpoint level (FastAPI TestClient) or the consumer
layer, not just isolated helpers.

Coverage map (directive T01-T14):
  D1  app.main imports and exposes the consumer endpoints.
  D2  operator authentication exists and fails closed.
  D3  generation status requires operator scope.
  D4  bundle paths are confined to NEPSE_BUNDLE_ROOT (+ optional pin).
  D5  persistence is audit-only; admitted_records stays 0 (Agent 8
      typed persistence verified separately — see T09 notes).
  D6  p166.v1 approval is bound to bundle_id + dataset_sha256.
  D7/D8 activation/rollback provenance — Agent 9 owned; tracked as
      expectedFailure until their isolation fix lands (T09).
  D9  external errors are sanitized.
  D10 decision_cutoff is required for PIT-sensitive operations.
"""
import hashlib
import importlib
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

CHC = "app.canonical_history_consumer"
TRUST = "app.research_trust"
MAIN = "app.main"

TEST_KEY = bytes.fromhex("ab" * 32)
TEST_KEY_ID = "k_" + hashlib.sha256(TEST_KEY).hexdigest()[:16]


def _import_fresh(name):
    sys.modules.pop(name, None)
    return importlib.import_module(name)


def _write_keyring(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    kr = directory / "operator_keyring.json"
    kr.write_text(json.dumps({"keys": [
        {"key_id": TEST_KEY_ID, "key_hex": TEST_KEY.hex()}]}))
    return kr


def _token(scope, *, key=TEST_KEY, kid=TEST_KEY_ID, ttl=3600, now=None):
    trust = _import_fresh(TRUST)
    return trust.issue_operator_token(key, kid, scope, ttl_seconds=ttl,
                                      now=now)


class RemediatedMainModuleImport(unittest.TestCase):
    """D1 (CRITICAL, remediated @bb9fc358): app.main must import and the
    consumer endpoints must be registered."""

    def test_main_module_imports(self):
        main = _import_fresh(MAIN)
        self.assertTrue(hasattr(main, "app"))
        routes = {r.path for r in main.app.routes}
        for p in ("/v1/research/consumer/import",
                  "/v1/research/consumer/status",
                  "/v1/research/consumer/activate",
                  "/v1/research/consumer/rollback"):
            self.assertIn(p, routes)

    def test_consumer_api_surface(self):
        chc = _import_fresh(CHC)
        self.assertTrue(hasattr(chc, "inspect_release_bundle"))
        self.assertTrue(hasattr(chc, "verify_release_gate_approval"))


class OperatorAuthenticationAcceptance(unittest.TestCase):
    """D2/D3: verify_operator_token exists, fails closed, and enforces
    scopes. Endpoint-level checks use FastAPI TestClient."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.krdir = self.tmp / "keys"
        self.kr = _write_keyring(self.krdir)
        self._env = {}
        for k in ("NEPSE_OPERATOR_KEYRING", "NEPSE_BUNDLE_ROOT",
                  "NEPSE_BUNDLE_SHA256", "NEPSE_RELEASE_GATE_APPROVAL",
                  "NEPSE_API_DATABASE"):
            self._env[k] = os.environ.get(k)
        os.environ["NEPSE_OPERATOR_KEYRING"] = str(self.kr)
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _client(self):
        from fastapi.testclient import TestClient
        main = _import_fresh(MAIN)
        return TestClient(main.app)

    # ---- unit level: verify_operator_token ----

    def test_missing_credentials_rejected(self):
        trust = _import_fresh(TRUST)
        for bad in (None, "", "   "):
            v = trust.verify_operator_token(bad)
            self.assertFalse(v["ok"])
            self.assertIn("missing_credentials", v["reasons"])

    def test_malformed_token_rejected(self):
        trust = _import_fresh(TRUST)
        for bad in ("garbage", "a.b", "a.b.c.d", ".x.y"):
            v = trust.verify_operator_token(f"Bearer {bad}")
            self.assertFalse(v["ok"], bad)

    def test_unknown_signer_rejected(self):
        trust = _import_fresh(TRUST)
        tok = _token("consumer:status", kid="k_unknown")
        # kid unknown to keyring -> reject even with self-consistent sig
        v = trust.verify_operator_token(f"Bearer {tok}")
        self.assertFalse(v["ok"])
        self.assertIn("unknown_signer", v["reasons"])

    def test_forged_signature_rejected(self):
        trust = _import_fresh(TRUST)
        tok = _token("consumer:status")
        kid, body, sig = tok.split(".")
        forged = f"{kid}.{body}.{'0' * 64}"
        v = trust.verify_operator_token(f"Bearer {forged}")
        self.assertFalse(v["ok"])
        self.assertIn("invalid_signature", v["reasons"])

    def test_wrong_scope_rejected(self):
        trust = _import_fresh(TRUST)
        tok = _token("consumer:status")
        v = trust.verify_operator_token(
            f"Bearer {tok}", required_scope="consumer:import")
        self.assertFalse(v["ok"])
        self.assertIn("insufficient_scope", v["reasons"])

    def test_expired_token_rejected(self):
        trust = _import_fresh(TRUST)
        past = datetime.now(timezone.utc) - timedelta(hours=2)
        tok = _token("consumer:status", ttl=-3600, now=past)
        v = trust.verify_operator_token(f"Bearer {tok}")
        self.assertFalse(v["ok"])
        self.assertIn("token_expired", v["reasons"])

    def test_unconfigured_keyring_fails_closed(self):
        trust = _import_fresh(TRUST)
        os.environ.pop("NEPSE_OPERATOR_KEYRING", None)
        tok = _token("consumer:status")
        v = trust.verify_operator_token(f"Bearer {tok}")
        self.assertFalse(v["ok"])
        self.assertIn("operator_keyring_unavailable", v["reasons"])

    def test_in_repo_keyring_refused(self):
        trust = _import_fresh(TRUST)
        inrepo = BACKEND / "tests" / "_inrepo_keyring.json"
        inrepo.write_text(json.dumps({"keys": [
            {"key_id": TEST_KEY_ID, "key_hex": TEST_KEY.hex()}]}))
        self.addCleanup(lambda: inrepo.unlink(missing_ok=True))
        v = trust.verify_operator_token(
            f"Bearer {_token('consumer:status')}",
            keyring_path=str(inrepo), repo_root=BACKEND)
        self.assertFalse(v["ok"])

    def test_valid_token_accepted(self):
        trust = _import_fresh(TRUST)
        tok = _token("consumer:status")
        v = trust.verify_operator_token(
            f"Bearer {tok}", required_scope="consumer:status")
        self.assertTrue(v["ok"], v["reasons"])
        self.assertEqual(v["key_id"], TEST_KEY_ID)

    # ---- endpoint level ----

    def test_status_requires_auth(self):
        c = self._client()
        r = c.get("/v1/research/consumer/status")
        self.assertEqual(r.status_code, 401)
        r = c.get("/v1/research/consumer/status",
                  headers={"Authorization": "Bearer garbage"})
        self.assertEqual(r.status_code, 401)

    def test_status_wrong_scope_rejected(self):
        c = self._client()
        tok = _token("consumer:import")
        r = c.get("/v1/research/consumer/status",
                  headers={"Authorization": f"Bearer {tok}"})
        self.assertEqual(r.status_code, 401)

    def test_status_authorized(self):
        os.environ["NEPSE_API_DATABASE"] = str(
            Path(tempfile.mkdtemp()) / "s.duckdb")
        c = self._client()
        tok = _token("consumer:status")
        r = c.get("/v1/research/consumer/status",
                  headers={"Authorization": f"Bearer {tok}"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["research_only"])
        self.assertEqual(r.json()["admitted_records"], 0)

    def test_mutating_endpoints_require_scope(self):
        c = self._client()
        body = {"bundle_json": "x", "release_id": "r",
                "generation_id": "g"}
        for path in ("/v1/research/consumer/import",
                     "/v1/research/consumer/activate",
                     "/v1/research/consumer/rollback"):
            r = c.post(path, json=body)
            self.assertEqual(r.status_code, 401, path)
            r = c.post(path, json=body,
                       headers={"Authorization": "Bearer garbage"})
            self.assertEqual(r.status_code, 401, path)
            # valid token but wrong scope
            tok = _token("consumer:status")
            r = c.post(path, json=body,
                       headers={"Authorization": f"Bearer {tok}"})
            self.assertEqual(r.status_code, 401, path)

    def test_import_requires_decision_cutoff(self):
        c = self._client()
        tok = _token("consumer:import")
        r = c.post("/v1/research/consumer/import",
                   json={"bundle_json": "whatever"},
                   headers={"Authorization": f"Bearer {tok}"})
        self.assertEqual(r.status_code, 422)
        self.assertIn("decision_cutoff", r.text)


class BundleConfinementAcceptance(unittest.TestCase):
    """D4: caller-selected bundles confined to NEPSE_BUNDLE_ROOT."""

    def setUp(self):
        import tests.test_canonical_history_consumer as t
        self.t = t
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = self.tmp / "repo"
        self.repo.mkdir(parents=True)
        self.krdir = self.tmp / "keys"
        self.kr = _write_keyring(self.krdir)
        self._env = {k: os.environ.get(k) for k in (
            "NEPSE_OPERATOR_KEYRING", "NEPSE_BUNDLE_ROOT",
            "NEPSE_BUNDLE_SHA256", "NEPSE_RELEASE_GATE_APPROVAL",
            "NEPSE_API_DATABASE")}
        os.environ["NEPSE_OPERATOR_KEYRING"] = str(self.kr)
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _client(self):
        from fastapi.testclient import TestClient
        main = _import_fresh(MAIN)
        return TestClient(main.app)

    def _import(self, candidate, tok_scope="consumer:import"):
        c = self._client()
        return c.post("/v1/research/consumer/import",
                      json={"bundle_json": candidate,
                            "decision_cutoff": "2026-02-01T00:00:00Z"},
                      headers={"Authorization":
                               f"Bearer {_token(tok_scope)}"})

    def test_unconfigured_root_fails_closed(self):
        os.environ.pop("NEPSE_BUNDLE_ROOT", None)
        r = self._import("evidence/x.json")
        self.assertEqual(r.status_code, 422)
        self.assertIn("bundle_root_not_configured", r.text)

    def test_arbitrary_absolute_path_rejected(self):
        os.environ["NEPSE_BUNDLE_ROOT"] = str(self.repo)
        outside = self.tmp / "outside.json"
        outside.write_text("{}")
        r = self._import(str(outside))
        self.assertEqual(r.status_code, 422)
        self.assertIn("bundle_path_escape", r.text)

    def test_traversal_rejected(self):
        os.environ["NEPSE_BUNDLE_ROOT"] = str(self.repo)
        r = self._import("../../etc/passwd")
        self.assertEqual(r.status_code, 422)
        self.assertIn("bundle_path_escape", r.text)

    def test_symlink_escape_rejected(self):
        os.environ["NEPSE_BUNDLE_ROOT"] = str(self.repo)
        outside = self.tmp / "real_bundle.json"
        outside.write_text("{}")
        link = self.repo / "link.json"
        link.symlink_to(outside)
        r = self._import("link.json")
        self.assertEqual(r.status_code, 422)
        # resolves outside the root -> escape (or explicit symlink reject)
        self.assertTrue("symlink" in r.text or "escape" in r.text)

    def test_symlink_within_root_rejected(self):
        os.environ["NEPSE_BUNDLE_ROOT"] = str(self.repo)
        target = self.repo / "real.json"
        target.write_text("{}")
        link = self.repo / "alias.json"
        link.symlink_to(target)
        r = self._import("alias.json")
        self.assertEqual(r.status_code, 422)
        self.assertIn("symlink", r.text)

    def test_sha256_pin_mismatch_rejected(self):
        os.environ["NEPSE_BUNDLE_ROOT"] = str(self.repo)
        os.environ["NEPSE_BUNDLE_SHA256"] = "0" * 64
        bp = self.t.build_bundle(self.repo, keyring_dir=self.krdir)
        r = self._import(str(bp.relative_to(self.repo)))
        self.assertEqual(r.status_code, 422)
        self.assertIn("bundle_sha256_mismatch", r.text)

    def test_confined_bundle_reaches_verification(self):
        """A bundle inside the trusted root passes confinement and is
        evaluated by inspect_release_bundle (gate still decides)."""
        os.environ["NEPSE_BUNDLE_ROOT"] = str(self.repo)
        os.environ["NEPSE_RELEASE_GATE_APPROVAL"] = str(
            self.repo / "evidence" / "release_gate_approval.json")
        os.environ["NEPSE_API_DATABASE"] = str(
            self.tmp / "imp.duckdb")
        bp = self.t.build_bundle(self.repo, keyring_dir=self.krdir)
        r = self._import(str(bp.relative_to(self.repo)))
        # verification runs; outcome depends on gate state — must NOT be
        # a confinement/path rejection
        self.assertNotIn("bundle_path_escape", r.text)
        self.assertNotIn("bundle_root_not_configured", r.text)


class ErrorSanitizationAcceptance(unittest.TestCase):
    """D9: external errors must not leak paths, credentials or traces."""

    SRC = (BACKEND / "app/main.py").read_text()

    def test_no_raw_exception_interpolation_in_consumer_endpoints(self):
        for frag in ('{exc}', "str(exc)"):
            for marker in ("Import inspection failed",
                           "Persistence failed", "Activation failed",
                           "Rollback failed"):
                self.assertNotIn(f'"{marker}: {{exc}}"', self.SRC)
                self.assertNotIn(f"f\"{marker}: {{exc}}\"", self.SRC)

    def test_sanitized_helpers_present(self):
        self.assertIn("_sanitized_http_error", self.SRC)
        self.assertIn("_sanitize_reasons", self.SRC)

    def test_sanitize_reasons_redacts_paths(self):
        main = _import_fresh(MAIN)
        reasons = main._sanitize_reasons(
            ["bundle_unreadable:[Errno 2] No such file: "
             "'/very/secret/path/bundle.json'",
             "payload_missing_or_escape:canonical/x.csv"])
        self.assertNotIn("/very/secret", reasons[0])
        self.assertIn("<path>", reasons[0])
        self.assertIn("canonical/x.csv", reasons[1])


class ApprovalBindingAcceptance(unittest.TestCase):
    """D6: p166.v1 approval bound to exact bundle identity."""

    def setUp(self):
        import tests.test_canonical_history_consumer as t
        self.t = t
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "repo"
        self.root.mkdir(parents=True)
        self.krdir = self.tmp / "keys"

    def _inspect(self, bp):
        chc = _import_fresh(CHC)
        return chc.inspect_release_bundle(
            bp, repo_root=self.root,
            keyring_path=self.krdir / "operator_keyring.json",
            decision_cutoff="2026-02-01T00:00:00Z")

    def test_approval_for_other_dataset_rejected(self):
        bp = self.t.build_bundle(
            self.root, keyring_dir=self.krdir,
            approval_over={"bundle_id": "staging_bundle_OTHER",
                           "dataset_sha256": "0" * 64})
        v = self._inspect(bp)
        self.assertFalse(v["admission_allowed"])
        self.assertTrue(any("approval_bundle_binding_mismatch" in r
                            for r in v["reasons"]))

    def test_bound_approval_admits_fixture_bundle(self):
        bp = self.t.build_bundle(self.root, keyring_dir=self.krdir)
        v = self._inspect(bp)
        self.assertTrue(v["gate_approval_authenticated"], v["reasons"])
        self.assertNotIn("approval_bundle_binding_mismatch",
                         v["reasons"])


class PersistenceContractAcceptance(unittest.TestCase):
    """D5: persistence stays audit-only — no silent promotion into
    certified/live stores; admitted_records remains 0."""

    def setUp(self):
        self._old = os.environ.get("NEPSE_API_DATABASE")
        os.environ["NEPSE_API_DATABASE"] = str(
            Path(tempfile.mkdtemp()) / "audit.duckdb")
        self.addCleanup(self._restore)

    def _restore(self):
        if self._old is None:
            os.environ.pop("NEPSE_API_DATABASE", None)
        else:
            os.environ["NEPSE_API_DATABASE"] = self._old

    def test_persist_is_audit_only_provisional(self):
        storage = _import_fresh("app.storage")
        storage.persist_generation({
            "records": [{"security_id": "AAA", "open": "100",
                         "high": "105", "low": "99", "close": "104",
                         "volume": "1000",
                         "trading_date": "2026-01-05"}],
            "release_id": "rel-audit", "generation_id": "gen-audit"})
        import duckdb
        con = duckdb.connect(os.environ["NEPSE_API_DATABASE"])
        try:
            cert = con.execute(
                "SELECT certification_status, eligibility_status,"
                " admitted_records FROM gen_certification").fetchall()
            ohlcv = con.execute(
                "SELECT COUNT(*) FROM gen_historical_ohlcv").fetchone()[0]
        finally:
            con.close()
        # nothing promoted: provisional/pending, zero admissions
        self.assertTrue(cert)
        for status, elig, admitted in cert:
            self.assertEqual(status, "PROVISIONAL")
            self.assertEqual(elig, "PENDING_REVIEW")
            self.assertEqual(admitted, 0)
        # typed OHLCV staging remains empty until Agent 8's typed
        # loader lands — placeholder rows are never fabricated
        self.assertEqual(ohlcv, 0)


class ActivationRollbackAcceptance(unittest.TestCase):
    """D7/D8: provenance + ownership. Agent 9 owns the isolation fix;
    the two runtime-rejection cases below are expectedFailure until it
    lands (T09). The PIT cutoff enforcement IS remediated here."""

    def setUp(self):
        self._old = os.environ.get("NEPSE_API_DATABASE")
        os.environ["NEPSE_API_DATABASE"] = str(
            Path(tempfile.mkdtemp()) / "audit.duckdb")
        self.storage = _import_fresh("app.storage")
        self.addCleanup(self._restore)

    def _restore(self):
        if self._old is None:
            os.environ.pop("NEPSE_API_DATABASE", None)
        else:
            os.environ["NEPSE_API_DATABASE"] = self._old

    def _seed_typed(self, rows):
        import duckdb
        con = duckdb.connect(os.environ["NEPSE_API_DATABASE"])
        try:
            con.execute("""
                CREATE TABLE IF NOT EXISTS gen_historical_ohlcv (
                    security_id VARCHAR, trading_date DATE,
                    open DECIMAL(18,2), high DECIMAL(18,2),
                    low DECIMAL(18,2), close DECIMAL(18,2),
                    volume BIGINT, generation_id VARCHAR,
                    schema_version VARCHAR, source_provenance JSON,
                    created_at_utc TIMESTAMPTZ,
                    eligibility_status VARCHAR,
                    PRIMARY KEY (security_id, trading_date, generation_id)
                )""")
            for sid, d, o, h, l, c, v in rows:
                con.execute(
                    "INSERT INTO gen_historical_ohlcv VALUES "
                    "(?,?,?,?,?,?,?,?,?,?,?,?)",
                    [sid, d, o, h, l, c, v, "gen-x", "1.0",
                     "{}", "2026-01-01T00:00:00+00:00",
                     "PENDING_REVIEW"])
            con.commit()
        finally:
            con.close()

    def test_future_dated_rows_withheld_by_cutoff(self):
        self._seed_typed([("1:AAA", "2026-01-05", 100, 105, 99, 104, 1000),
                          ("1:AAA", "2099-01-01", 1, 2, 0.5, 1.5, 10)])
        self.storage.DATA = {}
        res = self.storage.activate_generation(
            "rel-x", "gen-x", decision_cutoff="2026-02-01T00:00:00Z")
        self.assertEqual(res["status"], "activated")
        dates = {str(r["date"]) for r in self.storage.DATA.get("AAA", [])}
        self.assertIn("2026-01-05", dates)
        self.assertNotIn("2099-01-01", dates)

    def test_invalid_cutoff_blocked(self):
        res = self.storage.activate_generation(
            "rel-x", "gen-x", decision_cutoff="not-a-date")
        self.assertEqual(res["status"], "blocked")
        self.assertEqual(res["reason"], "invalid_decision_cutoff")

    @unittest.expectedFailure
    def test_activate_requires_generation_provenance(self):
        """D7 (Agent 9 owned): activation must re-verify generation
        provenance/eligibility before merging into live DATA."""
        self._seed_typed([("1:ZZZ", "2099-01-01", 0, 0, 0, 0, 0)])
        self.storage.DATA = {}
        res = self.storage.activate_generation(
            "rel-x", "gen-x", decision_cutoff="2100-01-01T00:00:00Z")
        # SECURE behavior would reject unverified/invalid rows;
        # fails while Agent 9's isolation fix is pending.
        self.assertNotEqual(res.get("status"), "activated")

    @unittest.expectedFailure
    def test_rollback_removes_only_owned_rows(self):
        """D8 (Agent 9 owned): rollback must not delete rows it did
        not add — DATA rows need generation provenance."""
        from datetime import date
        self.storage.DATA = {"AAA": [{
            "date": date(2026, 1, 5), "open": 100.0, "high": 105.0,
            "low": 99.0, "close": 104.0, "volume": 1000}]}
        self._seed_typed([("1:AAA", "2026-01-05", 1, 2, 0.5, 1.5, 10)])
        self.storage.activate_generation(
            "rel-x", "gen-x", decision_cutoff="2026-02-01T00:00:00Z")
        self.storage.rollback_generation("rel-x", "gen-x")
        # SECURE behavior preserves the pre-existing row; fails while
        # provenance tracking is pending.
        self.assertIn("AAA", self.storage.DATA)


class PitCutoffAcceptance(unittest.TestCase):
    """D10: decision_cutoff required and enforced."""

    def test_activate_endpoint_requires_cutoff(self):
        tmp = Path(tempfile.mkdtemp())
        krdir = tmp / "keys"
        kr = _write_keyring(krdir)
        old = {k: os.environ.get(k) for k in
               ("NEPSE_OPERATOR_KEYRING", "NEPSE_API_DATABASE")}
        os.environ["NEPSE_OPERATOR_KEYRING"] = str(kr)
        os.environ["NEPSE_API_DATABASE"] = str(tmp / "a.duckdb")
        try:
            from fastapi.testclient import TestClient
            main = _import_fresh(MAIN)
            c = TestClient(main.app)
            tok = _token("consumer:activate")
            r = c.post("/v1/research/consumer/activate",
                       json={"release_id": "r", "generation_id": "g"},
                       headers={"Authorization": f"Bearer {tok}"})
            self.assertEqual(r.status_code, 422)
            self.assertIn("decision_cutoff", r.text)
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


# ------------------------------------------------------------------
# Positive controls — bundle-verification guarantees that hold.
# ------------------------------------------------------------------

import tests.test_canonical_history_consumer as t  # noqa: E402


class BundleLayerControls(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "repo"
        self.root.mkdir(parents=True)
        self.krdir = self.tmp / "keys"

    def _inspect(self, bp, **kw):
        chc = _import_fresh(CHC)
        return chc.inspect_release_bundle(
            bp, repo_root=self.root,
            keyring_path=self.krdir / "operator_keyring.json",
            **kw)

    def test_control_forged_payload_hash_rejected(self):
        bp = t.build_bundle(self.root, mutate=lambda e: e[
            "payload_sha256"].__setitem__(
                "canonical/ohlcv_2026.csv", "0" * 64))
        v = self._inspect(bp, decision_cutoff="2026-02-01T00:00:00Z")
        self.assertEqual(v["status"], "BLOCKED")
        self.assertTrue(any("payload_sha256_mismatch" in r
                            for r in v["reasons"]))

    def test_control_unsigned_approval_rejected(self):
        bp = t.build_bundle(self.root, approval=False)
        appr = self.root / "evidence/release_gate_approval.json"
        if appr.exists():
            appr.unlink()
        v = self._inspect(bp, decision_cutoff="2026-02-01T00:00:00Z")
        self.assertEqual(v["status"], "BLOCKED")
        self.assertFalse(v["gate_approval_authenticated"])

    def test_control_missing_cutoff_still_blocked(self):
        bp = t.build_bundle(self.root)
        v = self._inspect(bp)
        self.assertEqual(v["status"], "BLOCKED")

    def test_control_path_traversal_payload_rejected(self):
        def m(e):
            e["payload_sha256"]["../escape.csv"] = "0" * 64
        bp = t.build_bundle(self.root, mutate=m)
        v = self._inspect(bp, decision_cutoff="2026-02-01T00:00:00Z")
        self.assertEqual(v["status"], "BLOCKED")
        self.assertTrue(any("payload_missing_or_escape" in r
                            or "payload_sha256_mismatch" in r
                            for r in v["reasons"]))


if __name__ == "__main__":
    unittest.main()

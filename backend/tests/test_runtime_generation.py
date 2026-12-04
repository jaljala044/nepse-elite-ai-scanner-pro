"""T09 regression tests: runtime generation manifest enforcement."""
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import portfolio_evidence, runtime_generation
from app import quarantine_guard
import verify_runtime_generation as vrg


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write(path: Path, content: bytes) -> tuple[Path, str]:
    path.write_bytes(content)
    return path, _sha(path)


def _manifest(tmp: Path, artifacts: dict, **overrides) -> tuple[Path, str]:
    doc = {
        "schema_version": "runtime_generation_manifest.v1",
        "generation_id": "gen-test-1",
        "artifacts": artifacts,
        "status": "ACTIVE",
    }
    doc.update(overrides)
    path = tmp / "generation.json"
    raw = json.dumps(doc, sort_keys=True).encode()
    path.write_bytes(raw)
    return path, hashlib.sha256(raw).hexdigest()


def _master_record():
    return {"security_id": "131", "symbol": "NABIL",
            "instrument_type": "equity", "status": "active",
            "valid_from": "2020-01-01", "valid_to": None,
            "evidence_id": "ev", "evidence_tier": "primary_nepse_notice",
            "stable_id_verified": False,
            "effective_date_verified": False}


class LoadGenerationTests(unittest.TestCase):
    def test_valid_manifest_loads(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            art, sha = _write(tmp / "a.json", b"[]")
            mpath, msha = _manifest(
                tmp, {"NEPSE_SECURITY_MASTER_JSON":
                      {"path": str(art), "sha256": sha}})
            doc, errors = runtime_generation.load_generation(mpath, msha)
            self.assertEqual(errors, [])
            self.assertEqual(doc["generation_id"], "gen-test-1")

    def test_digest_mismatch_and_bad_schema_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            art, sha = _write(tmp / "a.json", b"[]")
            mpath, _ = _manifest(
                tmp, {"NEPSE_SECURITY_MASTER_JSON":
                      {"path": str(art), "sha256": sha}})
            doc, errors = runtime_generation.load_generation(
                mpath, "0" * 64)
            self.assertIsNone(doc)
            self.assertTrue(errors)
            bad = tmp / "bad.json"
            bad.write_text(json.dumps({"schema_version": "other.v9"}))
            doc, errors = runtime_generation.load_generation(
                bad, _sha(bad))
            self.assertIsNone(doc)
            self.assertTrue(any("schema_version" in e for e in errors))

    def test_revoked_superseded_expired_rejected(self):
        cases = [{"revoked_at": "2026-12-01T00:00:00+00:00"},
                 {"superseded_by": "gen-2"},
                 {"status": "REVOKED"},
                 {"valid_until": "2020-01-01T00:00:00+00:00"},
                 {"valid_until": "garbage"}]
        for overrides in cases:
            with self.subTest(overrides=overrides), \
                    tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                art, sha = _write(tmp / "a.json", b"[]")
                mpath, msha = _manifest(
                    tmp, {"NEPSE_SECURITY_MASTER_JSON":
                          {"path": str(art), "sha256": sha}},
                    **overrides)
                doc, errors = runtime_generation.load_generation(
                    mpath, msha)
                self.assertIsNone(doc)
                self.assertTrue(errors)

    def test_untracked_env_and_missing_digest_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            mpath, msha = _manifest(
                tmp, {"NEPSE_NOT_A_TRACKED_ENV":
                      {"path": "/tmp/x", "sha256": "a" * 64},
                      "NEPSE_SECURITY_MASTER_JSON":
                      {"path": "/tmp/x"}})
            doc, errors = runtime_generation.load_generation(mpath, msha)
            self.assertIsNone(doc)
            self.assertTrue(any("untracked" in e for e in errors))
            self.assertTrue(any("sha256" in e for e in errors))


class ArtifactAuthorizationTests(unittest.TestCase):
    def _env(self, tmp: Path, master_content=b"[]"):
        master = tmp / "master.json"
        master.write_bytes(master_content)
        mpath, msha = _manifest(
            tmp, {"NEPSE_SECURITY_MASTER_JSON":
                  {"path": str(master), "sha256": _sha(master)}})
        env = {k: v for k, v in os.environ.items()
               if not k.startswith("NEPSE_")}
        env.update({
            "NEPSE_RUNTIME_GENERATION_JSON": str(mpath),
            "NEPSE_RUNTIME_GENERATION_SHA256": msha,
            "NEPSE_SECURITY_MASTER_JSON": str(master)})
        return env

    def test_enforcement_off_allows_anything(self):
        self.assertTrue(runtime_generation.artifact_authorized(
            "NEPSE_SECURITY_MASTER_JSON", "/nonexistent"))

    def test_matching_digest_authorized(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            env = self._env(tmp)
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertTrue(runtime_generation.artifact_authorized(
                    "NEPSE_SECURITY_MASTER_JSON",
                    env["NEPSE_SECURITY_MASTER_JSON"]))

    def test_mixed_generation_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            env = self._env(tmp)
            # Swap in different bytes under the same env var -> the
            # generation no longer authorizes this artifact.
            Path(env["NEPSE_SECURITY_MASTER_JSON"]).write_bytes(b"[{}]")
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertFalse(runtime_generation.artifact_authorized(
                    "NEPSE_SECURITY_MASTER_JSON",
                    env["NEPSE_SECURITY_MASTER_JSON"]))
                # Loader fails closed end-to-end.
                portfolio_evidence._JSON_CACHE.clear()
                self.assertEqual(
                    portfolio_evidence._load_security_master(), [])

    def test_artifact_missing_from_manifest_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            env = self._env(tmp)
            other = tmp / "other.json"
            other.write_text("[]")
            env["NEPSE_CORPORATE_ACTIONS_JSON"] = str(other)
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertFalse(runtime_generation.artifact_authorized(
                    "NEPSE_CORPORATE_ACTIONS_JSON", str(other)))

    def test_invalid_manifest_rejects_tracked_artifacts(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            master = tmp / "master.json"
            master.write_text("[]")
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith("NEPSE_")}
            env.update({
                "NEPSE_RUNTIME_GENERATION_JSON": str(tmp / "none.json"),
                "NEPSE_RUNTIME_GENERATION_SHA256": "0" * 64,
                "NEPSE_SECURITY_MASTER_JSON": str(master)})
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertFalse(runtime_generation.artifact_authorized(
                    "NEPSE_SECURITY_MASTER_JSON", str(master)))
                st = runtime_generation.generation_status()
                self.assertEqual(st["status"], "invalid")


class QuarantineGenerationTests(unittest.TestCase):
    def test_generation_mismatch_fails_quarantine_load(self):
        # A pinned generation that does not list the quarantine ledger
        # must reject it when enforcement is on.
        ledger = {"schema_version": "1.0", "exceptions": [],
                  "counts": {"total_exception_records": 0},
                  "source_audit": {"repositories": {},
                                   "source_audit_report_sha256": "a" * 64}}
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            lp = tmp / "q.json"
            lp.write_text(json.dumps(ledger))
            art, sha = _write(tmp / "m.json", b"{}")
            mpath, msha = _manifest(
                tmp, {"NEPSE_SECURITY_MASTER_JSON":
                      {"path": str(art), "sha256": sha}})
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith("NEPSE_")}
            env.update({
                "NEPSE_RUNTIME_GENERATION_JSON": str(mpath),
                "NEPSE_RUNTIME_GENERATION_SHA256": msha,
                "NEPSE_QUARANTINE_LEDGER": str(lp),
                "NEPSE_QUARANTINE_LEDGER_SHA256": _sha(lp)})
            with mock.patch.dict(os.environ, env, clear=True):
                with self.assertRaises(ValueError):
                    quarantine_guard.runtime_quarantine_keys()


class DiagnoseIntegrationTests(unittest.TestCase):
    def test_diagnose_reports_generation_status(self):
        from app import evidence_runtime_config as erc
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            master = tmp / "master.json"
            master.write_text(json.dumps([_master_record()]))
            mpath, msha = _manifest(
                tmp, {"NEPSE_SECURITY_MASTER_JSON":
                      {"path": str(master), "sha256": _sha(master)}},
                generation_id="gen-diag")
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith("NEPSE_")}
            env.update({
                "NEPSE_RUNTIME_GENERATION_JSON": str(mpath),
                "NEPSE_RUNTIME_GENERATION_SHA256": msha})
            with mock.patch.dict(os.environ, env, clear=True):
                report = erc.diagnose(database_path=":memory:")
            gen = report["runtime_generation"]
            self.assertEqual(gen["status"], "configured")
            self.assertEqual(gen["generation_id"], "gen-diag")
            self.assertIn("NEPSE_SECURITY_MASTER_JSON",
                          gen["tracked_artifacts"])
            self.assertIn("evidence_coverage", report)


class VerifyCliTests(unittest.TestCase):
    def test_check_and_activate_atomic_pointer(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            art, sha = _write(tmp / "master.json",
                              json.dumps([_master_record()]).encode())
            mpath, msha = _manifest(
                tmp, {"NEPSE_SECURITY_MASTER_JSON":
                      {"path": str(art), "sha256": sha}},
                generation_id="gen-cli")
            pointer = tmp / "active.json"
            rc = vrg.main(["check", "--manifest", str(mpath),
                           "--expected-sha256", msha])
            self.assertEqual(rc, 0)
            self.assertFalse(pointer.exists())
            rc = vrg.main(["activate", "--manifest", str(mpath),
                           "--expected-sha256", msha,
                           "--pointer", str(pointer)])
            self.assertEqual(rc, 0)
            doc = json.loads(pointer.read_text())
            self.assertEqual(doc["generation_id"], "gen-cli")
            self.assertEqual(doc["artifacts_verified"], 1)
            # status reports the active pointer
            rc = vrg.main(["status", "--pointer", str(pointer)])
            self.assertEqual(rc, 0)

    def test_activate_preserves_pointer_on_artifact_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            art, sha = _write(tmp / "master.json", b"[]")
            mpath, msha = _manifest(
                tmp, {"NEPSE_SECURITY_MASTER_JSON":
                      {"path": str(art), "sha256": sha}})
            pointer = tmp / "active.json"
            pointer.write_text('{"previous": true}')
            art.write_bytes(b"[{}]")  # tamper after manifest pin
            rc = vrg.main(["activate", "--manifest", str(mpath),
                           "--expected-sha256", msha,
                           "--pointer", str(pointer)])
            self.assertEqual(rc, 1)
            self.assertEqual(pointer.read_text(), '{"previous": true}')


if __name__ == "__main__":
    unittest.main()

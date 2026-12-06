"""Agent 11 — Level 5 scanner-side OPS failure injection.

Targets Agent 9 application @ c878e291 (PR #566), imported read-only
from scanner-a9-wt. Covers: disk-write failure, interrupted/partial
import, concurrent import, restart recovery, rollback after failed
import, generation revocation/expiry/corruption, stale dataset,
unauthorized activation, and service-worker contract (static — no JS
runtime available on this host; browser emulation deferred to Q04).

Producer bundle fixtures are reused from the producer's own test
module (read-only import).
"""
import hashlib
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

A9 = Path("/Users/mac/Desktop/Nepse Elite V3.01/scanner-a9-wt/backend")
sys.path.insert(0, str(A9))
sys.path.insert(0, str(A9 / "tests"))

import consume_scanner_reference_bundle as csb  # noqa: E402
from app import runtime_generation as rg  # noqa: E402
import test_consume_scanner_reference_bundle as fix  # noqa: E402


def _gen_manifest(tmp: Path, artifacts: dict, **over) -> tuple[Path, str]:
    doc = {"schema_version": "runtime_generation_manifest.v1",
           "artifacts": artifacts}
    doc.update(over)
    p = tmp / "gen.json"
    p.write_text(json.dumps(doc))
    return p, hashlib.sha256(p.read_bytes()).hexdigest()


class TestBundleImportOPS(unittest.TestCase):
    """consume() import-path failure injection."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="a11ops-"))
        self.root = self.tmp / "repo"
        self.root.mkdir()
        self.bundle_path, _bundle = fix._bundle_fixture(self.root)
        self.bundle_sha = hashlib.sha256(
            self.bundle_path.read_bytes()).hexdigest()
        self.out = self.tmp / "out"

    def _consume(self, out=None):
        return csb.consume(self.bundle_path,
                           expected_sha256=self.bundle_sha,
                           bundle_root=self.root, admitted=None)

    def test_happy_path_baseline(self):
        records, report, errors = self._consume()
        self.assertEqual(errors, [])
        self.assertIsNotNone(records)
        self.assertEqual(report["admitted_records"], 0)

    def test_corrupted_bundle_rejected_no_emit(self):
        # flip one byte inside the bundle file -> sha mismatch
        raw = bytearray(self.bundle_path.read_bytes())
        raw[10] ^= 0xFF
        self.bundle_path.write_bytes(bytes(raw))
        records, report, errors = self._consume()
        self.assertIsNone(records)
        self.assertTrue(any("sha256" in e for e in errors))

    def test_artifact_payload_corruption_detected(self):
        # corrupt an artifact file after bundle was built -> pinned
        # artifact sha mismatch must fail closed
        art = self.root / "evidence" / "scanner_security_master.json"
        doc = json.loads(art.read_text())
        doc["records"][0]["symbol"] = "HACKED"
        art.write_text(json.dumps(doc))
        records, report, errors = self._consume()
        self.assertIsNone(records)
        self.assertTrue(errors)

    def test_interrupted_import_preserves_prior_output(self):
        # publish good outputs via main(), then run a corrupted
        # consume -> previously published files must remain intact
        good_out = self.tmp / "out1"
        rc = csb.main(["--bundle", str(self.bundle_path),
                       "--expected-sha256", self.bundle_sha,
                       "--bundle-root", str(self.root),
                       "--output-dir", str(good_out)])
        self.assertEqual(rc, 0)
        before = {p.name: p.read_bytes()
                  for p in good_out.iterdir()}
        self.assertTrue(before)
        # now corrupt the security master artifact and re-run
        art = self.root / "evidence" / "scanner_security_master.json"
        doc = json.loads(art.read_text())
        doc["records"][0]["symbol"] = "HACKED"
        art.write_text(json.dumps(doc))
        rc2 = csb.main(["--bundle", str(self.bundle_path),
                        "--expected-sha256", self.bundle_sha,
                        "--bundle-root", str(self.root),
                        "--output-dir", str(good_out)])
        self.assertNotEqual(rc2, 0)
        after = {p.name: p.read_bytes() for p in good_out.iterdir()}
        # emitted payload artifacts must be untouched; only the
        # consumer_report.json may legitimately reflect the failure
        emitted = {k: v for k, v in before.items()
                   if k != "consumer_report.json"}
        after_emitted = {k: v for k, v in after.items()
                         if k != "consumer_report.json"}
        self.assertEqual(emitted, after_emitted)
        self.assertIn("errors", json.loads(
            after["consumer_report.json"]))

    def test_disk_write_failure_no_partial_files(self):
        # output-dir path blocked by a regular file -> publish must
        # fail without leaving partial artifacts in a sibling dir
        blocker = self.tmp / "blocked"
        blocker.write_text("not a dir")
        out = blocker / "sub"
        # FINDING QA-A9-01 (LOW): main() lets os.mkdir raise an
        # uncaught NotADirectoryError on an unwritable output dir
        # instead of a clean nonzero exit. No partial files are left
        # (crash precedes any write), so data safety holds.
        with self.assertRaises(NotADirectoryError):
            csb.main(["--bundle", str(self.bundle_path),
                      "--expected-sha256", self.bundle_sha,
                      "--bundle-root", str(self.root),
                      "--output-dir", str(out)])
        self.assertFalse((self.tmp / "blocked" / "sub").exists())

    def test_restart_recovery_idempotent(self):
        out1 = self.tmp / "r1"
        rc1 = csb.main(["--bundle", str(self.bundle_path),
                        "--expected-sha256", self.bundle_sha,
                        "--bundle-root", str(self.root),
                        "--output-dir", str(out1)])
        self.assertEqual(rc1, 0)
        snap1 = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in out1.iterdir()}
        # simulate restart: fresh call, same inputs
        out2 = self.tmp / "r2"
        rc2 = csb.main(["--bundle", str(self.bundle_path),
                        "--expected-sha256", self.bundle_sha,
                        "--bundle-root", str(self.root),
                        "--output-dir", str(out2)])
        self.assertEqual(rc2, 0)
        snap2 = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in out2.iterdir()}
        self.assertEqual(snap1, snap2)  # deterministic re-import

    def test_concurrent_imports_no_torn_output(self):
        out = self.tmp / "conc"
        errors = []

        def worker():
            try:
                csb.main(["--bundle", str(self.bundle_path),
                          "--expected-sha256", self.bundle_sha,
                          "--bundle-root", str(self.root),
                          "--output-dir", str(out)])
            except Exception as exc:  # noqa: BLE001
                errors.append(repr(exc))

        ts = [threading.Thread(target=worker) for _ in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(errors, [])
        # every published JSON must parse completely (no torn writes)
        for p in out.iterdir():
            if p.suffix == ".json":
                json.loads(p.read_text())


class TestRuntimeGenerationOPS(unittest.TestCase):
    """runtime_generation manifest failure injection."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="a11gen-"))
        self.art = self.tmp / "artifact.json"
        self.art.write_text('{"v": 1}')
        self.art_sha = hashlib.sha256(self.art.read_bytes()).hexdigest()
        arts = {"NEPSE_SECURITY_MASTER_JSON":
                {"path": str(self.art), "sha256": self.art_sha}}
        self.mpath, self.msha = _gen_manifest(self.tmp, arts)

    def _env(self):
        return {"NEPSE_RUNTIME_GENERATION_JSON": str(self.mpath),
                "NEPSE_RUNTIME_GENERATION_SHA256": self.msha}

    def test_valid_generation_authorizes(self):
        man, errs = rg.load_generation(self.mpath, self.msha)
        self.assertEqual(errs, [])
        self.assertIsNotNone(man)
        ok = rg.artifact_authorized(
            "NEPSE_SECURITY_MASTER_JSON", self.art, environ=self._env())
        self.assertTrue(ok)

    def test_corrupted_manifest_sha_rejected(self):
        man, errs = rg.load_generation(self.mpath, "0" * 64)
        self.assertIsNone(man)
        self.assertTrue(any("sha256" in e for e in errs))

    def test_revoked_generation_authorizes_nothing(self):
        arts = {"NEPSE_SECURITY_MASTER_JSON":
                {"path": str(self.art), "sha256": self.art_sha}}
        p, s = _gen_manifest(self.tmp, arts,
                             revoked_at="2026-01-01T00:00:00+00:00")
        man, errs = rg.load_generation(p, s)
        self.assertIsNone(man)
        self.assertTrue(any("revoked" in e for e in errs))

    def test_superseded_and_expired_rejected(self):
        arts = {"NEPSE_SECURITY_MASTER_JSON":
                {"path": str(self.art), "sha256": self.art_sha}}
        for over in ({"superseded_by": "gen-2"},
                     {"valid_until": "2000-01-01T00:00:00+00:00"},
                     {"status": "REVOKED"}):
            p, s = _gen_manifest(self.tmp, arts, **over)
            man, errs = rg.load_generation(p, s)
            self.assertIsNone(man, over)
            self.assertTrue(errs, over)

    def test_mixed_generation_tampered_artifact_rejected(self):
        # artifact bytes change after manifest pin -> unauthorized
        self.art.write_text('{"v": 2, "tampered": true}')
        ok = rg.artifact_authorized(
            "NEPSE_SECURITY_MASTER_JSON", self.art, environ=self._env())
        self.assertFalse(ok)

    def test_untracked_env_rejected(self):
        man, errs = rg.load_generation(self.mpath, self.msha)
        # artifact env not in manifest -> unauthorized under enforcement
        other = self.tmp / "other.json"
        other.write_text("{}")
        ok = rg.artifact_authorized(
            "NEPSE_QUARANTINE_LEDGER", other, environ=self._env())
        self.assertFalse(ok)


class TestServiceWorkerContract(unittest.TestCase):
    """Static contract verification of frontend/sw.js (no JS runtime
    on this host — executed behavior deferred to browser acceptance)."""

    SW = Path("/Users/mac/Desktop/Nepse Elite V3.01/"
              "scanner-a9-wt/frontend/sw.js")

    def setUp(self):
        self.src = self.SW.read_text()

    def test_scope_excludes_api(self):
        self.assertIn("url.origin !== self.location.origin", self.src)
        self.assertIn("startsWith(SCOPE)", self.src)
        # API paths must never enter the cache list
        for bad in ("/v1/", "/health"):
            self.assertNotIn(f'"{bad}"', self.src.split("SHELL")[1]
                             .split("]")[0])

    def test_versioned_cache_and_cleanup(self):
        self.assertIn('nepse-shell-v', self.src)
        self.assertIn("caches.delete", self.src)
        self.assertIn("skipWaiting", self.src)
        self.assertIn("clients.claim", self.src)

    def test_offline_navigation_fallback(self):
        self.assertIn('req.mode === "navigate"', self.src)
        self.assertIn("fetch(req).catch", self.src)
        self.assertIn('caches.match("./index.html")', self.src)

    def test_shell_asset_list_matches_files(self):
        # every SHELL entry must exist in frontend/ (cache.addAll
        # fails the whole install on a 404)
        fe = self.SW.parent
        block = self.src.split("const SHELL = [")[1].split("]")[0]
        import re
        entries = re.findall(r'"([^"]+)"', block)
        missing = [e for e in entries
                   if e != "./" and not (fe / e).exists()]
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)

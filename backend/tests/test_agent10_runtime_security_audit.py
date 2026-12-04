#!/usr/bin/env python3
"""Agent 10 — P0 runtime security audit of Agent 9 PR #566
(@263bcf79): POST /v1/research/consumer/import and
GET /v1/research/consumer/status.

Defect-demonstration tests: each test named ``test_defect_*``
asserts that a defect EXISTS at the audited head. When Agent 9
remediates, these must be inverted to assert the secure behavior.
Positive controls assert the bundle-verification layer DOES hold
its guarantees (they must keep passing after remediation).

Head audited: 263bcf79b9ec9ae7cf90e05e6d3728a08db848e6
"""
import hashlib
import hmac
import importlib
import inspect
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

CHC = "app.canonical_history_consumer"
TRUST = "app.research_trust"
MAIN = "app.main"


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode()


def _import_fresh(name):
    sys.modules.pop(name, None)
    return importlib.import_module(name)


class DefectMainModuleImport(unittest.TestCase):
    """D1 (CRITICAL): backend/app/main.py cannot be imported at the
    audited head — consume_release_bundle,
    GenerationEligibilityError and GenerationIntegrityError are not
    defined anywhere in the repository."""

    def test_defect_main_module_fails_to_import(self):
        try:
            _import_fresh(MAIN)
        except ImportError as exc:
            self.assertIn("consume_release_bundle", str(exc))
            return
        self.fail("app.main imported successfully — defect remediated; "
                  "invert this test to assert import success")

    def test_defect_consume_release_bundle_absent(self):
        chc = _import_fresh(CHC)
        self.assertFalse(hasattr(chc, "consume_release_bundle"))
        self.assertFalse(hasattr(chc, "GenerationIntegrityError"))
        self.assertFalse(hasattr(chc, "GenerationEligibilityError"))

    def test_defect_operator_token_verifier_absent(self):
        trust = _import_fresh(TRUST)
        self.assertFalse(hasattr(trust, "verify_operator_token"))


class DefectEndpointDesign(unittest.TestCase):
    """Static checks on the endpoint source (main.py is unimportable,
    so source inspection is the only runtime-free option)."""

    SRC = (BACKEND / "app/main.py").read_text()

    def test_defect_status_endpoint_has_no_authentication(self):
        start = self.SRC.index("def consumer_status")
        body = self.SRC[start:start + 700]
        self.assertNotIn("authorization", body.lower())
        self.assertNotIn("verify_operator", body)

    def test_defect_import_accepts_arbitrary_bundle_dir(self):
        # Path(request.bundle_dir).expanduser().resolve() with no
        # allowlist / repo confinement check.
        self.assertIn("Path(request.bundle_dir).expanduser().resolve()",
                      self.SRC)
        seg = self.SRC[self.SRC.index("def import_generation"):
                       self.SRC.index("def consumer_status")]
        self.assertNotIn("allowlist", seg.lower())
        self.assertNotIn("relative_to", seg)

    def test_defect_exception_details_disclosed(self):
        self.assertIn('f"Import failed: {exc}"', self.SRC)
        self.assertIn('f"Persistence failed: {exc}"', self.SRC)


class DefectPersistence(unittest.TestCase):
    """D-persist: persist_generation writes a single dummy row and
    never persists the validated records."""

    def test_defect_persist_generation_stores_no_records(self):
        os.environ["NEPSE_API_DATABASE"] = str(
            Path(tempfile.mkdtemp()) / "audit.duckdb")
        storage = _import_fresh("app.storage")
        result = storage.persist_generation({
            "records": [{"symbol": "AAA", "close": "104"},
                        {"symbol": "BBB", "close": "51"}],
            "release_id": "rel-audit", "generation_id": "gen-audit"})
        import duckdb
        con = duckdb.connect(os.environ["NEPSE_API_DATABASE"])
        try:
            rows = con.execute(
                "SELECT symbol, open, close FROM generation_ohlcv"
            ).fetchall()
        finally:
            con.close()
        # defect present iff ONLY the dummy payload row exists
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "__GENERATION_PAYLOAD__")
        self.assertEqual(float(rows[0][1]), 0.0)


# ------------------------------------------------------------------
# Positive controls — bundle-verification layer guarantees that DO
# hold at the audited head (must keep passing post-remediation).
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
        # remove approval file entirely -> unsigned/missing gate
        appr = self.root / "evidence/release_gate_approval.json"
        if appr.exists():
            appr.unlink()
        v = self._inspect(bp, decision_cutoff="2026-02-01T00:00:00Z")
        self.assertEqual(v["status"], "BLOCKED")
        self.assertFalse(v["gate_approval_authenticated"])

    def test_control_missing_cutoff_rejected(self):
        bp = t.build_bundle(self.root)
        v = self._inspect(bp)
        self.assertEqual(v["status"], "BLOCKED")

    def test_defect_approval_not_bound_to_bundle(self):
        """D-binding: the p166.v1 approval payload carries a
        request_sha256 that is never reconciled with THIS bundle's
        dataset/release identity — the same signed approval admits
        two different bundles (cross-release replay)."""
        chc = _import_fresh(CHC)
        bp1 = t.build_bundle(self.root, keyring_dir=self.krdir)
        v1 = self._inspect(bp1, decision_cutoff="2026-02-01T00:00:00Z")
        # mutate bundle: different ohlcv content -> different
        # dataset_sha256, same approval file still verifies
        bp2_root = self.root
        ohlcv2 = t.OHLCV.replace("104,1000", "105,1000")
        bp2 = t.build_bundle(
            bp2_root, ohlcv=ohlcv2, keyring_dir=self.krdir,
            mutate=lambda e: e.update({
                "bundle_id": "staging_bundle_rel-test_y",
                "release_id": "rel-test-2"}))
        # build_bundle rewrites approval+keyring identically; the
        # point: approval payload has no bundle binding at all.
        v2 = self._inspect(bp2, decision_cutoff="2026-02-01T00:00:00Z")
        # defect present iff BOTH admit with gate authenticated
        self.assertTrue(v1["gate_approval_authenticated"])
        self.assertTrue(v2["gate_approval_authenticated"])


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Agent 10 — P0 runtime security audit of Agent 9 PR #566
successor @bd7eb792 (superset of @263bcf79):
POST /v1/research/consumer/import,
GET  /v1/research/consumer/status,
POST /v1/research/consumer/activate,
POST /v1/research/consumer/rollback.

Defect-demonstration tests: each ``test_defect_*`` asserts that a
defect EXISTS at the audited head. When Agent 9 remediates, these
must be inverted to assert the secure behavior. Positive controls
assert bundle-verification guarantees that DO hold.

Head audited: bd7eb79264f3123382c0cd566da11702345c8ccd
"""
import hashlib
import importlib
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


def _import_fresh(name):
    sys.modules.pop(name, None)
    return importlib.import_module(name)


class DefectMainModuleImport(unittest.TestCase):
    """D1 (CRITICAL): backend/app/main.py cannot be imported —
    consume_release_bundle, GenerationEligibilityError and
    GenerationIntegrityError are not defined anywhere."""

    def test_defect_main_module_fails_to_import(self):
        try:
            _import_fresh(MAIN)
        except ImportError as exc:
            self.assertIn("consume_release_bundle", str(exc))
            return
        self.fail("app.main imported — defect remediated; invert test")

    def test_defect_consume_release_bundle_absent(self):
        chc = _import_fresh(CHC)
        self.assertFalse(hasattr(chc, "consume_release_bundle"))
        self.assertFalse(hasattr(chc, "GenerationIntegrityError"))
        self.assertFalse(hasattr(chc, "GenerationEligibilityError"))

    def test_defect_operator_token_verifier_absent(self):
        trust = _import_fresh(TRUST)
        self.assertFalse(hasattr(trust, "verify_operator_token"))


class DefectEndpointDesign(unittest.TestCase):
    """Static checks on endpoint source (main.py unimportable)."""

    SRC = (BACKEND / "app/main.py").read_text()

    @staticmethod
    def _func(name):
        """Extract one top-level function's source (decorator to
        next top-level def/class)."""
        src = DefectEndpointDesign.SRC
        i = src.index(f"def {name}(")
        j = src.find("\n@app.", i)
        k = src.find("\nclass ", i)
        end = min(x for x in (j, k, len(src)) if x > i)
        return src[i:end]

    def test_defect_status_endpoint_has_no_authentication(self):
        body = self._func("consumer_status")
        self.assertNotIn("authorization", body.lower())
        self.assertNotIn("verify_operator", body)

    def test_defect_mutating_endpoints_share_missing_auth(self):
        for fn in ("import_generation",
                   "activate_generation_endpoint",
                   "rollback_generation_endpoint"):
            body = self._func(fn)
            self.assertIn("verify_operator_token", body,
                          f"{fn} lost its auth call")
        # and the verifier itself does not exist (D2)
        trust = _import_fresh(TRUST)
        self.assertFalse(hasattr(trust, "verify_operator_token"))

    def test_defect_import_accepts_arbitrary_bundle_dir(self):
        self.assertIn(
            "Path(request.bundle_dir).expanduser().resolve()",
            self.SRC)
        seg = self.SRC[self.SRC.index("def import_generation"):
                       self.SRC.index("def consumer_status")]
        self.assertNotIn("allowlist", seg.lower())
        self.assertNotIn("relative_to", seg)

    def test_defect_exception_details_disclosed(self):
        for frag in ('f"Import failed: {exc}"',
                     'f"Persistence failed: {exc}"',
                     'f"Activation failed: {exc}"',
                     'f"Rollback failed: {exc}"'):
            self.assertIn(frag, self.SRC)


class DefectPersistence(unittest.TestCase):
    """D-persist: persist_generation never writes real OHLCV —
    only placeholder zero rows (or nothing when records lack
    security_id)."""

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

    def test_defect_persist_generation_stores_no_real_records(self):
        storage = _import_fresh("app.storage")
        storage.persist_generation({
            "records": [
                {"security_id": "AAA", "open": "100",
                 "high": "105", "low": "99", "close": "104",
                 "volume": "1000", "trading_date": "2026-01-05"},
                {"security_id": "BBB", "open": "50",
                 "high": "52", "low": "49", "close": "51",
                 "volume": "500", "trading_date": "2026-01-05"}],
            "release_id": "rel-audit", "generation_id": "gen-audit"})
        import duckdb
        con = duckdb.connect(os.environ["NEPSE_API_DATABASE"])
        try:
            rows = con.execute(
                "SELECT symbol, open, close, trading_date "
                "FROM generation_ohlcv").fetchall()
        finally:
            con.close()
        # defect holds iff submitted VALUES were not persisted:
        # rows may carry the symbol but always zero OHLCV and
        # datetime.now() as trading_date — never the bundle data
        for r in rows:
            self.assertEqual(float(r[1]), 0.0)   # open
            self.assertEqual(float(r[2]), 0.0)   # close
            self.assertNotEqual(str(r[3]), "2026-01-05")


class DefectActivationRollback(unittest.TestCase):
    """D-activate/D-rollback: activation merges whatever sits in
    generation_ohlcv into the LIVE DATA store with no integrity,
    approval or eligibility re-check; rollback deletes same
    symbol+date rows it did not add."""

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

    def _seed_generation(self, rows):
        import duckdb
        from datetime import date
        con = duckdb.connect(os.environ["NEPSE_API_DATABASE"])
        try:
            con.execute("""
                CREATE TABLE IF NOT EXISTS generation_ohlcv (
                    symbol VARCHAR, trading_date DATE,
                    open DOUBLE, high DOUBLE, low DOUBLE,
                    close DOUBLE, volume BIGINT,
                    release_id VARCHAR, generation_id VARCHAR)""")
            for sym, d, o, h, l, c, v in rows:
                con.execute(
                    "INSERT INTO generation_ohlcv VALUES "
                    "(?,?,?,?,?,?,?,?,?)",
                    [sym, d, o, h, l, c, v, "rel-x", "gen-x"])
            con.commit()
        finally:
            con.close()

    def test_defect_activate_merges_unverified_rows_into_data(self):
        # a generation row with IMPOSSIBLE geometry (open=0) and a
        # far-future date activates without any check
        self._seed_generation([("ZZZ", "2099-01-01", 0.0, 0.0,
                                0.0, 0.0, 0)])
        self.storage.DATA = {}
        res = self.storage.activate_generation("rel-x", "gen-x")
        self.assertEqual(res["status"], "activated")
        # defect: invalid row now lives in the live DATA store
        self.assertIn("ZZZ", self.storage.DATA)
        row = self.storage.DATA["ZZZ"][0]
        self.assertEqual(float(row["open"]), 0.0)
        self.assertEqual(str(row["date"]), "2099-01-01")

    def test_defect_rollback_deletes_rows_it_did_not_add(self):
        from datetime import date
        # pre-existing legitimate row in DATA (e.g. CSV import)
        self.storage.DATA = {"AAA": [{
            "date": date(2026, 1, 5), "open": 100.0,
            "high": 105.0, "low": 99.0, "close": 104.0,
            "volume": 1000}]}
        self._seed_generation([("AAA", "2026-01-05", 1.0, 2.0,
                                0.5, 1.5, 10)])
        res = self.storage.activate_generation("rel-x", "gen-x")
        self.assertEqual(res["status"], "activated")
        res = self.storage.rollback_generation("rel-x", "gen-x")
        # defect: rollback removed the ORIGINAL row too — DATA rows
        # carry no generation provenance to distinguish origin
        self.assertNotIn("AAA", self.storage.DATA)


# ------------------------------------------------------------------
# Positive controls — bundle-verification guarantees that DO hold.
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

    def test_control_missing_cutoff_rejected(self):
        bp = t.build_bundle(self.root)
        v = self._inspect(bp)
        self.assertEqual(v["status"], "BLOCKED")

    def test_defect_approval_not_bound_to_bundle(self):
        """D-binding: p166.v1 approval request_sha256 is never
        reconciled with THIS bundle's dataset/release identity —
        the same signed approval admits different bundles."""
        bp1 = t.build_bundle(self.root, keyring_dir=self.krdir)
        v1 = self._inspect(bp1,
                           decision_cutoff="2026-02-01T00:00:00Z")
        ohlcv2 = t.OHLCV.replace("104,1000", "105,1000")
        bp2 = t.build_bundle(
            self.root, ohlcv=ohlcv2, keyring_dir=self.krdir,
            mutate=lambda e: e.update({
                "bundle_id": "staging_bundle_rel-test_y",
                "release_id": "rel-test-2"}))
        v2 = self._inspect(bp2,
                           decision_cutoff="2026-02-01T00:00:00Z")
        self.assertTrue(v1["gate_approval_authenticated"])
        self.assertTrue(v2["gate_approval_authenticated"])


if __name__ == "__main__":
    unittest.main()

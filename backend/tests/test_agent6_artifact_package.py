"""A9-RT-02: genuine Agent-6 artifact package regression tests.

Verifies the committed producer package under
data/agent6_market_intelligence/ — manifest presence, per-file
SHA-256 binding, producer-consumer schema compatibility, and
fail-closed behavior on missing/corrupt/mismatched manifests.
"""
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from app.agent6_market_intelligence import (
    Agent6MarketIntelligenceStore, REQUIRED_DATASETS)

PKG = (Path(__file__).resolve().parents[2]
       / "data" / "agent6_market_intelligence")
MANIFEST = PKG / "agent6_artifact_manifest.json"


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


class GenuinePackageTests(unittest.TestCase):
    def test_manifest_present_and_wellformed(self):
        self.assertTrue(MANIFEST.is_file(), "agent6_artifact_manifest.json absent")
        m = json.loads(MANIFEST.read_text())
        self.assertEqual(m["schema_version"],
                         "agent6-market-intelligence-artifacts/1.0.0")
        self.assertEqual(m["admitted_records"], 0)
        self.assertFalse(m["certified"])
        self.assertFalse(m["production_promotion_allowed"])
        self.assertEqual(m["producer"]["engine_commit"],
                         "96265d39e1b5f0f2638eab070183739697d2b453")
        for name in REQUIRED_DATASETS:
            self.assertIn(name, m["datasets"])
            entry = m["datasets"][name]
            self.assertEqual(entry["path"], REQUIRED_DATASETS[name])
            # declared hash must match the actual committed bytes
            self.assertEqual(_sha(PKG / entry["path"]), entry["sha256"],
                             name)
        self.assertIn("trading_calendar", m["datasets"])

    def test_store_loads_all_datasets_ok(self):
        store = Agent6MarketIntelligenceStore(PKG)
        self.assertIsNone(store.manifest_error)
        for name in REQUIRED_DATASETS:
            self.assertEqual(store.datasets[name]["status"], "ok", name)
            self.assertGreater(store.datasets[name]["row_count"], 0)

    def test_snapshot_genuine_decision(self):
        snap = Agent6MarketIntelligenceStore(PKG).snapshot()
        self.assertEqual(snap["research_only"], True)
        self.assertFalse(snap["production_authorization"])
        self.assertEqual(snap["admitted_records"], 0)
        self.assertEqual(snap["decision_date"], "2026-12-03")

    def test_missing_manifest_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for f in PKG.iterdir():
                if f.is_file():
                    shutil.copy2(f, root / f.name)
            (root / "agent6_artifact_manifest.json").unlink()
            store = Agent6MarketIntelligenceStore(root)
            for name in REQUIRED_DATASETS:
                self.assertEqual(store.datasets[name]["status"],
                                 "withheld")
                self.assertIn("manifest", store.datasets[name]["reason"])

    def test_corrupt_manifest_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for f in PKG.iterdir():
                if f.is_file():
                    shutil.copy2(f, root / f.name)
            (root / "agent6_artifact_manifest.json").write_text("{bad json")
            store = Agent6MarketIntelligenceStore(root)
            for name in REQUIRED_DATASETS:
                self.assertEqual(store.datasets[name]["status"],
                                 "withheld")

    def test_mismatched_hash_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for f in PKG.iterdir():
                if f.is_file():
                    shutil.copy2(f, root / f.name)
            m = json.loads((root / "agent6_artifact_manifest.json")
                           .read_text())
            m["datasets"]["regime"]["sha256"] = "0" * 64
            (root / "agent6_artifact_manifest.json").write_text(
                json.dumps(m))
            store = Agent6MarketIntelligenceStore(root)
            self.assertEqual(store.datasets["regime"]["status"],
                             "withheld")
            self.assertIn("hash_mismatch",
                          store.datasets["regime"]["reason"])
            # unrelated datasets unaffected
            self.assertEqual(store.datasets["breadth"]["status"], "ok")

    def test_stale_manifest_hash_after_tamper_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for f in PKG.iterdir():
                if f.is_file():
                    shutil.copy2(f, root / f.name)
            # tamper with a dataset byte, keep manifest -> mismatch
            target = root / REQUIRED_DATASETS["breadth"]
            data = target.read_bytes()
            target.write_bytes(data[:-2] + b"XX")
            store = Agent6MarketIntelligenceStore(root)
            self.assertEqual(store.datasets["breadth"]["status"],
                             "withheld")
            self.assertIn("hash_mismatch",
                          store.datasets["breadth"]["reason"])


if __name__ == "__main__":
    unittest.main()

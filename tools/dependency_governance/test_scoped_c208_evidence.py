"""Contract checks for the preserved, scoped C208 CI evidence artifact."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs/dependency-governance/C208_SCOPED_EVIDENCE.json"
HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")


class ScopedC208EvidenceTests(unittest.TestCase):
    def test_scoped_capture_provenance_and_limits_are_explicit(self):
        doc = json.loads(EVIDENCE.read_text(encoding="utf-8"))
        self.assertEqual(doc["schema"], "nepse-dependency-c208-scoped-evidence/1")
        source = doc["source"]
        self.assertEqual(source["pull_request"], 589)
        self.assertEqual(
            source["capture_time_head"],
            "ac7b11a35a29987ca61251d365b9619cea183282",
        )
        self.assertEqual(
            source["pull_request_head_observed_later"],
            "e5918e18273fc6279444c9521d6b35f3bc117753",
        )
        self.assertEqual(source["checkout_ref"], "refs/pull/589/merge")
        self.assertEqual(
            source["checkout_commit"],
            "ee177c08f633a9514d311eeb46ad6be3d895424b",
        )
        self.assertEqual(source["artifact_name"], "resolved-metadata-ci.json")
        self.assertIn("producer-reported", source["provenance"])
        self.assertEqual(len(source["capture_jobs"]), 4)
        self.assertEqual(len(set(source["capture_jobs"])), 4)

        self.assertEqual(set(doc["scopes"]), {"python", "backend", "research", "api"})
        for name, scope in doc["scopes"].items():
            with self.subTest(scope=name):
                self.assertIsInstance(scope["job"], int)
                self.assertGreater(scope["job"], 0)
                self.assertRegex(scope["reported_sha256"], HEX64)
                self.assertGreater(scope["python"], 0)
                self.assertGreaterEqual(scope["debian"], 0)
                self.assertGreaterEqual(scope["npm"], 0)

        self.assertTrue(doc["limitations"])
        self.assertIn(
            "capture-time head " + source["capture_time_head"],
            " ".join(doc["limitations"]),
        )
        self.assertEqual(doc["production"], {
            "status": "HOLD", "ai_buy": "DISABLED", "admitted_records": 0,
        })


if __name__ == "__main__":
    unittest.main()

import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from authorization_acceptance import run_acceptance
from test_consume_scanner_reference_bundle import _bundle_fixture, _sha


class AcceptanceRunnerTests(unittest.TestCase):
    def test_records_commits_digests_and_counts(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            root = tmp / "producer"
            root.mkdir()
            bundle_path, _ = _bundle_fixture(root)
            # Fake git repos for commit recording.
            for repo in (root, tmp / "consumer"):
                (repo).mkdir(exist_ok=True)
                subprocess.run(["git", "init", "-q", str(repo)],
                               check=True)
                subprocess.run(["git", "-C", str(repo),
                                "-c", "user.email=t@t", "-c", "user.name=t",
                                "commit", "-qm", "init", "--allow-empty"],
                               check=True)
            consumer = tmp / "consumer"
            out = tmp / "acceptance.json"
            record, rc = run_acceptance(
                producer_repo=root, producer_ref="HEAD",
                consumer_repo=consumer, bundle_path=bundle_path,
                expected_bundle_sha256=_sha(bundle_path),
                bundle_root=root)
            self.assertEqual(rc, 0)
            self.assertEqual(record["integration_result"], "passed")
            self.assertEqual(record["schema_compatibility"], "compatible")
            self.assertEqual(record["evidence_classification"],
                             "review_only")
            self.assertEqual(record["authorization_status"],
                             "review_only")
            self.assertEqual(len(record["producer"]["commit"]), 40)
            self.assertEqual(len(record["consumer"]["commit"]), 40)
            self.assertEqual(record["bundle"]["actual_sha256"],
                             _sha(bundle_path))
            self.assertEqual(record["counts"]
                             ["security_master_accepted"], 2)
            self.assertEqual(record["counts"]
                             ["corporate_action_candidates_reviewed"], 1)
            self.assertEqual(record["counts"]
                             ["corporate_actions_accepted_for_runtime"], 0)

    def test_sha_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            root = tmp / "producer"
            root.mkdir()
            bundle_path, _ = _bundle_fixture(root)
            record, rc = run_acceptance(
                producer_repo=root, producer_ref="HEAD",
                consumer_repo=root, bundle_path=bundle_path,
                expected_bundle_sha256="0" * 64,
                bundle_root=root)
            self.assertEqual(rc, 2)
            self.assertEqual(record["integration_result"], "failed")
            self.assertTrue(record["errors"])


if __name__ == "__main__":
    unittest.main()

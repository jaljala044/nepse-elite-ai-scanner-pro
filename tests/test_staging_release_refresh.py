import hashlib, json, subprocess, sys, tempfile, unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "staging_release_refresh.py"

def sha(b): return hashlib.sha256(b).hexdigest()

class ReleaseRefreshTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name)
        self.pdir = self.root / "payload"; self.pdir.mkdir()
        (self.pdir / "canonical").mkdir()
        payload = b"date,symbol,close\n2024-01-01,AAA,100\n"
        (self.pdir / "canonical" / "ohlcv_2024.csv").write_bytes(payload)
        self.manifest = {
            "bundle_id": "staging_bundle_rel-2026-12-02n_2026-12-02n",
            "dataset_sha256": "0" * 64,
            "admitted_records": 0,
            "activation": {"requires_authenticated_release_gate": True,
                           "self_activation": "FORBIDDEN"},
            "dataset_admission_states": {"ohlcv": "RESEARCH_ONLY",
                                         "broker_aggregates": "BLOCKED"},
            "files": [{"path": "canonical/ohlcv_2024.csv", "present": True,
                       "hash_ok": True, "bytes": len(payload),
                       "rows": 1, "sha256": sha(payload)}],
        }
        self.mpath = self.root / "bundle.json"
        self.mpath.write_text(json.dumps(self.manifest))

    def run_cli(self, *extra):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--manifest", str(self.mpath),
             "--payload-dir", str(self.pdir), *extra],
            capture_output=True, text=True)

    def test_dry_run_ok(self):
        r = self.run_cli("--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("DRY-RUN OK", r.stdout)

    def test_apply_writes_marker(self):
        r = self.run_cli()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.root / ".last-applied-staging_bundle_rel-2026-12-02n_2026-12-02n").exists())

    def test_tampered_payload_rejected(self):
        (self.pdir / "canonical" / "ohlcv_2024.csv").write_bytes(b"date,symbol,close\n2024-01-01,AAA,999\n")
        r = self.run_cli("--dry-run")
        self.assertEqual(r.returncode, 2)
        self.assertIn("sha256 mismatch", r.stderr)

    def test_missing_payload_rejected(self):
        (self.pdir / "canonical" / "ohlcv_2024.csv").unlink()
        r = self.run_cli("--dry-run")
        self.assertEqual(r.returncode, 2)
        self.assertIn("payload missing", r.stderr)

    def test_admitted_records_require_gate_evidence(self):
        self.manifest["admitted_records"] = 5
        self.mpath.write_text(json.dumps(self.manifest))
        r = self.run_cli("--dry-run")
        self.assertEqual(r.returncode, 2)
        self.assertIn("release-gate-evidence", r.stderr)

    def test_self_activation_allowed_rejected(self):
        self.manifest["activation"]["self_activation"] = "ALLOWED"
        self.mpath.write_text(json.dumps(self.manifest))
        r = self.run_cli("--dry-run")
        self.assertEqual(r.returncode, 2)

    def test_path_traversal_rejected(self):
        self.manifest["files"][0]["path"] = "../etc/passwd"
        self.mpath.write_text(json.dumps(self.manifest))
        r = self.run_cli("--dry-run")
        self.assertEqual(r.returncode, 2)
        self.assertIn("unsafe or duplicate path", r.stderr)

    def test_bad_bundle_id_rejected(self):
        self.manifest["bundle_id"] = "latest"
        self.mpath.write_text(json.dumps(self.manifest))
        r = self.run_cli("--dry-run")
        self.assertEqual(r.returncode, 2)

if __name__ == "__main__":
    unittest.main()

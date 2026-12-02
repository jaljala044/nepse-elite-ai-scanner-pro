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
        fsha = sha(payload)
        self.manifest = {
            "schema": "nepse-release-manifest/2", "schema_version": 1,
            "kind": "staging_release_bundle",
            "bundle_id": "staging_bundle_rel-2026-12-02n_2026-12-02n",
            "release_id": "rel-2026-12-02n",
            "dataset_sha256": "0" * 64,
            "payload_sha256": {"canonical/ohlcv_2024.csv": fsha},
            "release_manifest_sha256": "f" * 64,
            "record_eligibility": {"certification_ledger": "canonical/cert.csv",
                                   "certification_ledger_sha256": "a" * 64},
            "admitted_records": 0,
            "activation": {"requires_authenticated_release_gate": True,
                           "self_activation": "FORBIDDEN"},
            "staging_only": True, "research_only": True,
            "production_activation": False,
            "dataset_admission_states": {"ohlcv": "RESEARCH_ONLY",
                                         "broker_aggregates": "BLOCKED"},
            "files": [{"path": "canonical/ohlcv_2024.csv", "present": True,
                       "hash_ok": True, "bytes": len(payload),
                       "rows": 1, "sha256": fsha},
                      {"path": "canonical/cert.csv", "present": True,
                       "hash_ok": True, "bytes": 4, "rows": 0,
                       "sha256": "a" * 64}],
        }
        (self.pdir / "canonical" / "cert.csv").write_bytes(b"h\n")
        # fix cert sha to actual
        csha = sha(b"h\n")
        self.manifest["record_eligibility"]["certification_ledger_sha256"] = csha
        self.manifest["files"][1]["sha256"] = csha
        self.manifest["files"][1]["bytes"] = 2
        self.manifest["payload_sha256"]["canonical/cert.csv"] = csha
        self.mpath = self.root / "bundle.json"
        self.mpath.write_text(json.dumps(self.manifest))

    def run_cli(self, *extra):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--manifest", str(self.mpath),
             "--payload-dir", str(self.pdir), *extra],
            capture_output=True, text=True)

    def write(self): self.mpath.write_text(json.dumps(self.manifest))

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

    def test_missing_payload_rejected(self):
        (self.pdir / "canonical" / "ohlcv_2024.csv").unlink()
        r = self.run_cli("--dry-run")
        self.assertEqual(r.returncode, 2)
        self.assertIn("payload missing", r.stderr)

    def test_nonzero_admission_always_rejected(self):
        self.manifest["admitted_records"] = 5
        self.write()
        r = self.run_cli("--dry-run")
        self.assertEqual(r.returncode, 2)
        self.assertIn("admitted_records", r.stderr)

    def test_self_activation_allowed_rejected(self):
        self.manifest["activation"]["self_activation"] = "ALLOWED"
        self.write()
        self.assertEqual(self.run_cli("--dry-run").returncode, 2)

    def test_production_activation_rejected(self):
        self.manifest["production_activation"] = True
        self.write()
        self.assertEqual(self.run_cli("--dry-run").returncode, 2)

    def test_research_only_false_rejected(self):
        self.manifest["research_only"] = False
        self.write()
        self.assertEqual(self.run_cli("--dry-run").returncode, 2)

    def test_unsupported_schema_rejected(self):
        self.manifest["schema"] = "nepse-release-manifest/9"
        self.write()
        self.assertEqual(self.run_cli("--dry-run").returncode, 2)

    def test_missing_required_key_rejected(self):
        del self.manifest["payload_sha256"]
        self.write()
        r = self.run_cli("--dry-run")
        self.assertEqual(r.returncode, 2)
        self.assertIn("missing required keys", r.stderr)

    def test_path_traversal_rejected(self):
        self.manifest["files"][0]["path"] = "../etc/passwd"
        self.write()
        r = self.run_cli("--dry-run")
        self.assertEqual(r.returncode, 2)
        self.assertIn("unsafe", r.stderr)

    def test_duplicate_normalized_path_rejected(self):
        dup = dict(self.manifest["files"][0]); dup["path"] = "canonical//ohlcv_2024.csv"
        self.manifest["files"].append(dup)
        self.write()
        r = self.run_cli("--dry-run")
        self.assertEqual(r.returncode, 2)
        self.assertIn("duplicate", r.stderr)

    def test_payload_sha_binding_mismatch_rejected(self):
        self.manifest["payload_sha256"]["canonical/ohlcv_2024.csv"] = "0" * 64
        self.write()
        self.assertEqual(self.run_cli("--dry-run").returncode, 2)

    def test_certification_ledger_binding_mismatch_rejected(self):
        self.manifest["record_eligibility"]["certification_ledger_sha256"] = "b" * 64
        self.write()
        self.assertEqual(self.run_cli("--dry-run").returncode, 2)

    def test_bad_bundle_id_rejected(self):
        self.manifest["bundle_id"] = "latest"
        self.write()
        self.assertEqual(self.run_cli("--dry-run").returncode, 2)

    def test_symlink_payload_rejected(self):
        (self.pdir / "canonical" / "link.csv").symlink_to("ohlcv_2024.csv")
        f = dict(self.manifest["files"][0]); f["path"] = "canonical/link.csv"
        f["sha256"] = self.manifest["files"][0]["sha256"]
        f["bytes"] = self.manifest["files"][0]["bytes"]
        self.manifest["files"].append(f)
        self.manifest["payload_sha256"]["canonical/link.csv"] = f["sha256"]
        self.write()
        r = self.run_cli("--dry-run")
        self.assertEqual(r.returncode, 2)
        self.assertIn("symlink", r.stderr)

    def test_unsigned_gate_evidence_rejected(self):
        # admitted>0 rejected before evidence is even consulted
        self.manifest["admitted_records"] = 1
        self.write()
        ev = self.root / "ev.json"
        ev.write_text(json.dumps({"bundle_id": "staging_bundle_rel-2026-12-02n_2026-12-02n",
                                  "dataset_sha256": "0" * 64}))
        r = self.run_cli("--release-gate-evidence", str(ev))
        self.assertEqual(r.returncode, 2)

    def test_import_db_transactional(self):
        db = self.root / "staging.duckdb"
        r = self.run_cli("--import-db", str(db))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("IMPORTED", r.stdout)
        import duckdb
        con = duckdb.connect(str(db), read_only=True)
        tbls = [r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables").fetchall()]
        self.assertTrue(any("ohlcv_2024" in t for t in tbls), tbls)
        con.close()

    # ---- TASK01 mandatory acceptance A-H ----

    def test_A_incorrect_dataset_digest_rejected(self):
        r = self.run_cli("--dry-run", "--expected-digest", "1" * 64)
        self.assertEqual(r.returncode, 2)
        self.assertIn("expected digest", r.stderr)

    def test_A2_correct_expected_digest_accepted(self):
        r = self.run_cli("--dry-run", "--expected-digest", "0" * 64)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_B_missing_payload_hash_entry_rejected(self):
        del self.manifest["payload_sha256"]["canonical/cert.csv"]
        self.write()
        r = self.run_cli("--dry-run")
        self.assertEqual(r.returncode, 2)
        self.assertIn("coverage", r.stderr)

    def test_C_missing_ledger_binding_rejected(self):
        del self.manifest["record_eligibility"]["certification_ledger_sha256"]
        self.write()
        r = self.run_cli("--dry-run")
        self.assertEqual(r.returncode, 2)
        self.assertIn("certification-ledger", r.stderr)

    def test_D_sanitized_table_collision_rejected(self):
        for name, content in (("a-b.csv", b"x\n1\n"), ("a_b.csv", b"x\n2\n")):
            p = self.pdir / "canonical" / name
            p.write_bytes(content)
            h = sha(content)
            self.manifest["files"].append(
                {"path": f"canonical/{name}", "present": True, "hash_ok": True,
                 "bytes": len(content), "rows": 1, "sha256": h})
            self.manifest["payload_sha256"][f"canonical/{name}"] = h
        self.write()
        r = self.run_cli("--import-db", str(self.root / "d.duckdb"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("collision", r.stderr)

    def test_E_modified_values_same_count_detected(self):
        import duckdb
        db = self.root / "v.duckdb"
        r = self.run_cli("--import-db", str(db))
        self.assertEqual(r.returncode, 0, r.stderr)
        # tamper: change a value keeping row count identical
        con = duckdb.connect(str(db))
        tbl = [r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_name LIKE '%ohlcv%'").fetchall()][0]
        con.execute(f'UPDATE "{tbl}" SET close=999 WHERE symbol=\'AAA\'')
        con.close()
        r2 = self.run_cli("--verify-db", str(db))
        self.assertEqual(r2.returncode, 2)
        self.assertIn("digest mismatch", r2.stderr)

    def _import_two_gens(self):
        db = self.root / "gen.duckdb"
        r = self.run_cli("--import-db", str(db))
        self.assertEqual(r.returncode, 0, r.stderr)
        # generation B: different payload + bundle id
        payload_b = b"date,symbol,close\n2024-02-01,BBB,200\n"
        (self.pdir / "canonical" / "ohlcv_2024.csv").write_bytes(payload_b)
        hb = sha(payload_b)
        self.manifest["bundle_id"] = "staging_bundle_rel-2026-12-02o_2026-12-02o"
        self.manifest["release_id"] = "rel-2026-12-02o"
        self.manifest["payload_sha256"]["canonical/ohlcv_2024.csv"] = hb
        self.manifest["files"][0]["sha256"] = hb
        self.manifest["files"][0]["bytes"] = len(payload_b)
        self.write()
        r = self.run_cli("--import-db", str(db))
        self.assertEqual(r.returncode, 0, r.stderr)
        return db

    def test_F_generation_switch_and_rollback(self):
        import duckdb
        db = self._import_two_gens()
        # currently active = gen B (BBB/200); rollback -> gen A (AAA/100)
        r = self.run_cli("--import-db", str(db), "--rollback")
        self.assertEqual(r.returncode, 0, r.stderr)
        con = duckdb.connect(str(db), read_only=True)
        view = [r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_name='ohlcv_2024'").fetchall()]
        self.assertTrue(view, "stable view ohlcv_2024 missing")
        rows = con.execute('SELECT symbol, close FROM "ohlcv_2024"').fetchall()
        self.assertEqual(rows, [("AAA", 100.0)], rows)
        con.close()

    def test_G_failed_import_preserves_previous_generation(self):
        db = self.root / "g.duckdb"
        self.assertEqual(self.run_cli("--import-db", str(db)).returncode, 0)
        # corrupt payload -> import must fail atomically, gen A stays active
        (self.pdir / "canonical" / "ohlcv_2024.csv").write_bytes(b"corrupt\n")
        r = self.run_cli("--import-db", str(db))
        self.assertEqual(r.returncode, 2)
        import duckdb
        con = duckdb.connect(str(db), read_only=True)
        rows = con.execute('SELECT symbol FROM "ohlcv_2024"').fetchall()
        self.assertEqual(rows, [("AAA",)], rows)
        con.close()

    def test_H_fabricated_approval_rejected(self):
        ev = self.root / "fake.json"
        ev.write_text(json.dumps({"signature": "forged", "approval": "self"}))
        self.manifest["admitted_records"] = 3
        self.write()
        r = self.run_cli("--dry-run", "--release-gate-evidence", str(ev))
        self.assertEqual(r.returncode, 2)

if __name__ == "__main__":
    unittest.main()

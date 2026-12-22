import hashlib, json, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "staging_release_refresh.py"
ORCHESTRATOR = ROOT / "scripts" / "staging_refresh_orchestrator.sh"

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
        # certification summary (mandatory): generation identity + canonical
        # digest binding, matching Agent 8's producer algorithm
        (self.pdir / "certification").mkdir()
        canon_digest = sha("".join(
            f"{p}:{h}\n" for p, h in
            (("canonical/ohlcv_2024.csv", fsha), ("canonical/cert.csv", csha))
        ).encode())
        summ = json.dumps({"generation_id": "rel-2026-12-02n",
                           "canonical_files_sha256": canon_digest,
                           "eligible_records": 0}).encode()
        (self.pdir / "certification" / "summary.json").write_bytes(summ)
        ssha = sha(summ)
        self.manifest["record_eligibility"]["certification_summary"] = \
            "certification/summary.json"
        self.manifest["record_eligibility"]["certification_summary_sha256"] = ssha
        self.manifest["record_eligibility"]["eligible_records"] = 0
        self.manifest["files"].append(
            {"path": "certification/summary.json", "present": True,
             "hash_ok": True, "bytes": len(summ), "rows": 1, "sha256": ssha})
        self.manifest["payload_sha256"]["certification/summary.json"] = ssha
        # dataset_sha256 = Agent 8 algorithm over sorted path:sha lines
        self.manifest["dataset_sha256"] = sha("".join(
            f"{p}:{h}\n" for p, h in sorted(
                (f["path"], f["sha256"]) for f in self.manifest["files"])
        ).encode())
        self.mpath = self.root / "bundle.json"
        self.mpath.write_text(json.dumps(self.manifest))

    def run_cli(self, *extra, auth=True):
        args = [sys.executable, str(SCRIPT), "--manifest", str(self.mpath),
                "--payload-dir", str(self.pdir)]
        # certified imports require an authenticated expected digest; tests
        # supply the fixture's declared dataset_sha256 unless auth=False
        if auth and "--import-db" in extra and "--expected-digest" not in extra \
                and "--rollback" not in extra and "--verify-db" not in extra:
            extra = (*extra, "--expected-digest", self.manifest["dataset_sha256"])
        args += list(extra)
        return subprocess.run(args, capture_output=True, text=True, cwd=ROOT)

    def run_orchestrator(self, db, state_dir, *, app_url=None):
        args = ["bash", str(ORCHESTRATOR), "--manifest", str(self.mpath),
                "--payload-dir", str(self.pdir), "--expected-digest",
                self.manifest["dataset_sha256"], "--import-db", str(db),
                "--state-dir", str(state_dir)]
        if app_url:
            args += ["--app-url", app_url]
        return subprocess.run(args, capture_output=True, text=True, cwd=ROOT)

    def write(self): self.mpath.write_text(json.dumps(self.manifest))

    def _resign(self):
        """Recompute certification summary + dataset_sha256 after mutations,
        matching Agent 8's producer algorithms exactly."""
        canon = "".join(f"{f['path']}:{f['sha256']}\n" for f in self.manifest["files"]
                        if f["path"].startswith("canonical/"))
        summ = json.dumps({
            "generation_id": self.manifest["release_id"],
            "canonical_files_sha256": sha(canon.encode()),
            "eligible_records": 0}).encode()
        (self.pdir / "certification" / "summary.json").write_bytes(summ)
        ssha = sha(summ)
        for f in self.manifest["files"]:
            if f["path"] == "certification/summary.json":
                f["bytes"], f["sha256"] = len(summ), ssha
        self.manifest["payload_sha256"]["certification/summary.json"] = ssha
        self.manifest["record_eligibility"]["certification_summary_sha256"] = ssha
        self.manifest["dataset_sha256"] = sha("".join(
            f"{p}:{h}\n" for p, h in sorted(
                (f["path"], f["sha256"]) for f in self.manifest["files"])
        ).encode())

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
        again = self.run_cli("--import-db", str(db))
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("IDEMPOTENT", again.stdout)

    # ---- TASK01 mandatory acceptance A-H ----

    def test_A_incorrect_dataset_digest_rejected(self):
        r = self.run_cli("--dry-run", "--expected-digest", "1" * 64)
        self.assertEqual(r.returncode, 2)
        self.assertIn("expected digest", r.stderr)

    def test_A2_correct_expected_digest_accepted(self):
        r = self.run_cli("--dry-run", "--expected-digest",
                         self.manifest["dataset_sha256"])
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
        self._resign()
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
        self._resign()
        self.write()
        r = self.run_cli("--import-db", str(db))
        self.assertEqual(r.returncode, 0, r.stderr)
        return db

    def test_F_generation_switch_and_rollback(self):
        import duckdb
        db = self._import_two_gens()
        # currently active = gen B (BBB/200); rollback -> gen A (AAA/100)
        r = self.run_cli("--import-db", str(db), "--rollback",
                         "--expected-active-bundle",
                         "staging_bundle_rel-2026-12-02o_2026-12-02o")
        self.assertEqual(r.returncode, 0, r.stderr)
        con = duckdb.connect(str(db), read_only=True)
        view = [r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_name='ohlcv_2024'").fetchall()]
        self.assertTrue(view, "stable view ohlcv_2024 missing")
        rows = con.execute('SELECT symbol, close FROM "ohlcv_2024"').fetchall()
        self.assertEqual(rows, [("AAA", 100.0)], rows)
        con.close()

    def test_rollback_refuses_if_active_bundle_changed(self):
        import duckdb
        db = self.root / "guarded-rollback.duckdb"
        db = self._import_two_gens()
        wrong = self.run_cli("--import-db", str(db), "--rollback",
                             "--expected-active-bundle", "not-the-active-bundle")
        self.assertEqual(wrong.returncode, 2)
        self.assertIn("active bundle changed", wrong.stderr)
        con = duckdb.connect(str(db), read_only=True)
        active = con.execute(
            "SELECT active_bundle FROM staging_release_state WHERE id=1"
        ).fetchone()[0]
        con.close()
        self.assertEqual(active, self.manifest["bundle_id"])

    def test_orchestrator_noop_health_failure_does_not_rollback(self):
        import duckdb
        db = self.root / "orchestrator-idempotent.duckdb"
        first = self.run_orchestrator(db, self.root / "state-first")
        self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
        second_state = self.root / "state-second"
        second = self.run_orchestrator(
            db, second_state, app_url="http://127.0.0.1:1")
        self.assertNotEqual(second.returncode, 0)
        log_text = (second_state / "orchestrator.log").read_text()
        self.assertIn("IDEMPOTENT", log_text)
        self.assertIn("rollback skipped: import was an idempotent no-op", log_text)
        con = duckdb.connect(str(db), read_only=True)
        active = con.execute(
            "SELECT active_bundle FROM staging_release_state WHERE id=1"
        ).fetchone()[0]
        con.close()
        self.assertEqual(active, self.manifest["bundle_id"])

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

    # ---- TASK01 D38-D44 acceptance ----

    def _add_csv(self, name, content, rows=1):
        p = self.pdir / "canonical" / name
        p.write_bytes(content)
        h = sha(content)
        self.manifest["files"].append(
            {"path": f"canonical/{name}", "present": True, "hash_ok": True,
             "bytes": len(content), "rows": rows, "sha256": h})
        self.manifest["payload_sha256"][f"canonical/{name}"] = h
        self._resign()

    def test_TA_actual_aggregate_mismatch_rejected(self):
        # declared dataset_sha256 == expected, but authenticated aggregate
        # differs from recomputed actual content aggregate
        r = self.run_cli("--dry-run", "--expected-aggregate", "1" * 64)
        self.assertEqual(r.returncode, 2)
        self.assertIn("aggregate", r.stderr)

    def test_TB_generation_view_set_switch_and_rollback(self):
        import duckdb
        db = self.root / "tb.duckdb"
        # gen A: ohlcv + y_dataset
        self._add_csv("y_data.csv", b"k\n1\n")
        self.write()
        self.assertEqual(self.run_cli("--import-db", str(db)).returncode, 0)
        # gen B: ohlcv (changed) + z_dataset, no y
        payload_b = b"date,symbol,close\n2024-03-01,CCC,300\n"
        (self.pdir / "canonical" / "ohlcv_2024.csv").write_bytes(payload_b)
        h = sha(payload_b)
        self.manifest["files"][0]["sha256"] = h
        self.manifest["files"][0]["bytes"] = len(payload_b)
        self.manifest["payload_sha256"]["canonical/ohlcv_2024.csv"] = h
        self.manifest["bundle_id"] = "staging_bundle_rel-2026-12-02p_2026-12-02p"
        self.manifest["release_id"] = "rel-2026-12-02p"
        # drop y file entry+payload, add z
        self.manifest["files"] = [f for f in self.manifest["files"]
                                  if f["path"] != "canonical/y_data.csv"]
        del self.manifest["payload_sha256"]["canonical/y_data.csv"]
        (self.pdir / "canonical" / "y_data.csv").unlink()
        self._add_csv("z_data.csv", b"k\n9\n")
        self.write()
        self.assertEqual(self.run_cli("--import-db", str(db)).returncode, 0)
        con = duckdb.connect(str(db), read_only=True)
        views = {r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_type='VIEW'").fetchall()}
        self.assertIn("z_data", views); self.assertNotIn("y_data", views)
        con.close()
        # rollback -> gen A restored: y back, z gone, ohlcv=AAA
        r = self.run_cli("--import-db", str(db), "--rollback",
                         "--expected-active-bundle",
                         "staging_bundle_rel-2026-12-02p_2026-12-02p")
        self.assertEqual(r.returncode, 0, r.stderr)
        con = duckdb.connect(str(db), read_only=True)
        views = {r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_type='VIEW'").fetchall()}
        self.assertIn("y_data", views); self.assertNotIn("z_data", views)
        self.assertEqual(con.execute('SELECT symbol FROM "ohlcv_2024"').fetchall(),
                         [("AAA",)])
        con.close()

    def test_TC_conflicting_generation_id_rejected(self):
        import duckdb
        db = self.root / "tc.duckdb"
        self.assertEqual(self.run_cli("--import-db", str(db)).returncode, 0)
        # same bundle_id, different content
        payload_c = b"date,symbol,close\n2024-01-01,ZZZ,1\n"
        (self.pdir / "canonical" / "ohlcv_2024.csv").write_bytes(payload_c)
        h = sha(payload_c)
        self.manifest["files"][0]["sha256"] = h
        self.manifest["files"][0]["bytes"] = len(payload_c)
        self.manifest["payload_sha256"]["canonical/ohlcv_2024.csv"] = h
        self._resign()
        self.write()
        r = self.run_cli("--import-db", str(db))
        self.assertEqual(r.returncode, 2)
        self.assertIn("DIFFERENT content", r.stderr)
        con = duckdb.connect(str(db), read_only=True)
        self.assertEqual(con.execute('SELECT symbol FROM "ohlcv_2024"').fetchall(),
                         [("AAA",)])
        con.close()

    def test_TD_idempotent_resubmit(self):
        db = self.root / "td.duckdb"
        self.assertEqual(self.run_cli("--import-db", str(db)).returncode, 0)
        r = self.run_cli("--import-db", str(db))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("IDEMPOTENT", r.stdout)

    def test_TD2_idempotent_generation_reactivates_after_pointer_rollback(self):
        import duckdb
        db = self.root / "td2.duckdb"
        original_bundle = self.manifest["bundle_id"]
        original_release = self.manifest["release_id"]
        first = self.run_cli("--import-db", str(db))
        self.assertEqual(first.returncode, 0, first.stderr)
        self.manifest["bundle_id"] = "staging_bundle_rel-2026-12-03a_2026-12-03a"
        self.manifest["release_id"] = "rel-2026-12-03a"
        self._resign()
        self.write()
        second = self.run_cli("--import-db", str(db))
        self.assertEqual(second.returncode, 0, second.stderr)
        self.manifest["bundle_id"] = original_bundle
        self.manifest["release_id"] = original_release
        self._resign()
        self.write()
        retry = self.run_cli("--import-db", str(db))
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertIn("REACTIVATED", retry.stdout)
        con = duckdb.connect(str(db), read_only=True)
        active = con.execute(
            "SELECT active_bundle FROM staging_release_state WHERE id=1"
        ).fetchone()[0]
        con.close()
        self.assertEqual(active, original_bundle)

    def test_manifest_file_requires_a_valid_bound_digest(self):
        (self.pdir / "manifest.json").write_text('{"schema":"generation"}')
        self.manifest["release_manifest_sha256"] = ""
        self.write()
        bad = self.run_cli("--dry-run")
        self.assertEqual(bad.returncode, 2)
        self.assertIn("release_manifest_sha256 missing or malformed",
                      bad.stderr)
        self.manifest["release_manifest_sha256"] = sha(
            (self.pdir / "manifest.json").read_bytes())
        self.write()
        good = self.run_cli("--dry-run")
        self.assertEqual(good.returncode, 0, good.stderr)

    def test_TE_case_insensitive_collision_rejected(self):
        self._add_csv("ABC.csv", b"x\n1\n")
        self._add_csv("abc.csv", b"x\n2\n")
        self.write()
        r = self.run_cli("--dry-run")
        # case-only path variants are caught as duplicate normalized paths
        # (pass 1) or identifier collisions (import); either is a rejection
        if r.returncode == 0:
            r = self.run_cli("--import-db", str(self.root / "te.duckdb"))
        self.assertEqual(r.returncode, 2)
        self.assertTrue("collision" in r.stderr or "duplicate" in r.stderr,
                        r.stderr)

    def test_TF_column_type_change_detected(self):
        import duckdb
        db = self.root / "tf.duckdb"
        self.assertEqual(self.run_cli("--import-db", str(db)).returncode, 0)
        con = duckdb.connect(str(db))
        tbl = [r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_name LIKE '%ohlcv%'").fetchall()][0]
        con.execute(f'ALTER TABLE "{tbl}" ALTER COLUMN close TYPE VARCHAR')
        con.close()
        r = self.run_cli("--verify-db", str(db))
        self.assertEqual(r.returncode, 2)
        self.assertIn("tampering", r.stderr)

    def test_TH_missing_authenticated_digest_blocks_import(self):
        r = self.run_cli("--import-db", str(self.root / "th.duckdb"), auth=False)
        self.assertEqual(r.returncode, 2)
        self.assertIn("expected-digest", r.stderr)

    # ---- TASK01 D47-D53 adversarial cases ----

    def test_UA_tampered_payload_with_refreshed_manifest_rejected(self):
        # attacker modifies payload AND updates all manifest hashes, but the
        # independently expected ORIGINAL dataset digest must still reject
        orig_digest = self.manifest["dataset_sha256"]
        (self.pdir / "canonical" / "ohlcv_2024.csv").write_bytes(
            b"date,symbol,close\n2024-01-01,AAA,999\n")
        h = sha(b"date,symbol,close\n2024-01-01,AAA,999\n")
        self.manifest["files"][0]["sha256"] = h
        self.manifest["files"][0]["bytes"] = 38
        self.manifest["payload_sha256"]["canonical/ohlcv_2024.csv"] = h
        self._resign()   # attacker refreshes every self-declared hash
        self.write()
        r = self.run_cli("--dry-run", "--expected-digest", orig_digest)
        self.assertEqual(r.returncode, 2)

    def test_UB_missing_certification_summary_rejected(self):
        del self.manifest["record_eligibility"]["certification_summary"]
        self.write()
        r = self.run_cli("--dry-run")
        self.assertEqual(r.returncode, 2)
        self.assertIn("certification-summary", r.stderr)

    def test_UC_view_redirected_to_obsolete_gen_detected(self):
        import duckdb
        db = self._import_two_gens()   # active=B(02o)
        # simulate attacker repointing the live view at a stale table name
        con = duckdb.connect(str(db))
        con.execute('CREATE OR REPLACE VIEW "ohlcv_2024" AS '
                    'SELECT * FROM "staging_gen_rel_2026_12_02n_2026_12_02n_ohlcv_2024"')
        con.close()
        r = self.run_cli("--verify-db", str(db))
        self.assertEqual(r.returncode, 2)
        self.assertIn("tampering", r.stderr)

    def test_UD_metadata_and_values_tamper_caught_by_expected_digest(self):
        import duckdb, hashlib as hl
        db = self.root / "ud.duckdb"
        self.assertEqual(self.run_cli("--import-db", str(db)).returncode, 0)
        # attacker modifies values AND stored digests consistently
        con = duckdb.connect(str(db))
        tbl = [r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_name LIKE '%ohlcv%'").fetchall()][0]
        con.execute(f'UPDATE "{tbl}" SET close=close+5')
        gm = con.execute("SELECT manifest_json FROM staging_release_generations").fetchone()[0]
        gj = json.loads(gm)
        for info in gj["views"].values():
            cols = list(info["columns"])
            collist = ",".join(f'"{c}"' for c in cols)
            n, s1, s2 = con.execute(
                f'SELECT count(*), coalesce(sum(hash({collist}) % 1000000007),0),'
                f' coalesce(sum(hash({collist}) % 1000000009),0) FROM "{info["table"]}"'
            ).fetchone()
            info["digest"] = {"count": n, "digest": f"{s1}:{s2}"}
        con.execute("UPDATE staging_release_generations SET manifest_json=?",
                    [json.dumps(gj)])
        con.close()
        # internally consistent now — only an EXTERNAL authenticated state
        # digest can catch it; a wrong expected digest must be rejected
        r = self.run_cli("--verify-db", str(db),
                         "--expected-state-digest", "0" * 64)
        self.assertEqual(r.returncode, 2)
        self.assertIn("state digest", r.stderr)

    def test_UE_corrupt_previous_gen_blocks_rollback(self):
        import duckdb
        db = self._import_two_gens()   # active=B(02o), previous=A(02n)
        # corrupt gen A table (previous generation)
        con = duckdb.connect(str(db))
        con.execute('UPDATE "staging_gen_rel_2026_12_02n_2026_12_02n_ohlcv_2024" '
                    "SET close=close+1")
        con.close()
        r = self.run_cli("--import-db", str(db), "--rollback",
                         "--expected-active-bundle",
                         "staging_bundle_rel-2026-12-02o_2026-12-02o")
        self.assertEqual(r.returncode, 2)
        self.assertIn("rollback refused", r.stderr)
        con = duckdb.connect(str(db), read_only=True)
        st = con.execute("SELECT active_bundle FROM staging_release_state").fetchone()
        self.assertIn("02o", st[0])  # current generation still active
        con.close()

    def test_UF_leading_zero_identifier_preserved(self):
        import duckdb
        # security_id with leading zeros must survive as exact text
        (self.pdir / "canonical" / "ids.csv").write_bytes(
            b"security_id,symbol,close\n0012,AAA,100.10\n")
        content = b"security_id,symbol,close\n0012,AAA,100.10\n"
        h = sha(content)
        self.manifest["files"].append(
            {"path": "canonical/ids.csv", "present": True, "hash_ok": True,
             "bytes": len(content), "rows": 1, "sha256": h})
        self.manifest["payload_sha256"]["canonical/ids.csv"] = h
        self._resign()
        self.write()
        db = self.root / "uf.duckdb"
        self.assertEqual(self.run_cli("--import-db", str(db)).returncode, 0)
        con = duckdb.connect(str(db), read_only=True)
        row = con.execute('SELECT security_id, close FROM "ids"').fetchone()
        self.assertEqual(str(row[0]), "0012")
        # Decimal precision: 100.10 must not become float artifact
        self.assertNotEqual(str(row[1]), "100.09999999999999")
        con.close()

    def test_UG_decimal_precision_preserved(self):
        import duckdb
        db = self.root / "ug.duckdb"
        self.assertEqual(self.run_cli("--import-db", str(db)).returncode, 0)
        con = duckdb.connect(str(db), read_only=True)
        typ = con.execute(
            "SELECT data_type FROM information_schema.columns "
            "WHERE table_name LIKE '%ohlcv%' AND column_name='close'").fetchone()
        self.assertIn("DECIMAL", typ[0])
        con.close()

    # ---- eligible_records gate (Level-2 certified release) ----

    def _set_eligible(self, n=1):
        self.manifest["record_eligibility"]["eligible_records"] = n
        # certification summary must carry the same count (producer
        # copies it verbatim); rebuild summary + rebind hashes
        summ = json.dumps({
            "generation_id": self.manifest["release_id"],
            "canonical_files_sha256": sha("".join(
                f"{f['path']}:{f['sha256']}\n" for f in self.manifest["files"]
                if f["path"].startswith("canonical/")).encode()),
            "eligible_records": n}).encode()
        (self.pdir / "certification" / "summary.json").write_bytes(summ)
        ssha = sha(summ)
        for f in self.manifest["files"]:
            if f["path"] == "certification/summary.json":
                f["bytes"], f["sha256"] = len(summ), ssha
        self.manifest["payload_sha256"]["certification/summary.json"] = ssha
        self.manifest["record_eligibility"]["certification_summary_sha256"] = ssha
        self.manifest["dataset_sha256"] = sha("".join(
            f"{p}:{h}\n" for p, h in sorted(
                (f["path"], f["sha256"]) for f in self.manifest["files"])
        ).encode())
        self.write()

    def _gate_evidence(self):
        ev = self.root / "gate_ev.json"
        ev.write_text(json.dumps({
            "bundle_id": self.manifest["bundle_id"],
            "dataset_sha256": self.manifest["dataset_sha256"],
            "approval": {"decision": "APPROVED", "synthetic": True}}))
        return ev

    def test_UH_eligible_rejected_without_flag(self):
        self._set_eligible(1)
        r = self.run_cli("--dry-run")
        self.assertEqual(r.returncode, 2)
        self.assertIn("eligible_records", r.stderr)

    def test_UH2_eligible_flag_without_gate_evidence_rejected(self):
        self._set_eligible(1)
        r = self.run_cli("--dry-run", "--allow-eligible-records")
        # dry-run returns before gate check; import path must reject
        db = self.root / "uh2.duckdb"
        r = self.run_cli("--import-db", str(db), "--allow-eligible-records")
        self.assertEqual(r.returncode, 2)
        self.assertIn("release-gate-evidence", r.stderr)

    def test_UH3_truthy_structural_approval_cannot_authorize_eligible_rows(self):
        self._set_eligible(1)
        ev = self._gate_evidence()
        db = self.root / "uh3.duckdb"
        dry = self.run_cli("--dry-run")
        self.assertEqual(dry.returncode, 2)
        self.assertIn("eligible_records", dry.stderr)
        db = self.root / "uh3.duckdb"
        imported = self.run_cli("--import-db", str(db),
                                "--allow-eligible-records",
                                "--release-gate-evidence", str(ev))
        self.assertEqual(imported.returncode, 2)
        self.assertIn("cryptographic release-gate verifier unavailable",
                      imported.stderr)
        self.assertFalse(db.exists())

    def test_UH4_eligible_gate_evidence_wrong_bundle_rejected(self):
        self._set_eligible(1)
        ev = self.root / "gate_bad.json"
        ev.write_text(json.dumps({
            "bundle_id": "staging_bundle_rel-1999-01-01a_1999-01-01a",
            "dataset_sha256": self.manifest["dataset_sha256"],
            "approval": {"decision": "APPROVED"}}))
        db = self.root / "uh4.duckdb"
        r = self.run_cli("--import-db", str(db),
                         "--allow-eligible-records",
                         "--release-gate-evidence", str(ev))
        self.assertEqual(r.returncode, 2)

if __name__ == "__main__":
    unittest.main()

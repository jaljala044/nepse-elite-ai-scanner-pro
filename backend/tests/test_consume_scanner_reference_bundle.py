import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from consume_scanner_reference_bundle import consume, main


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write(path: Path, payload) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    return path


def _sm_record(sid="131", symbol="NABIL", **overrides):
    rec = {"security_id": sid, "symbol": symbol,
           "instrument_type": "equity", "status": "active",
           "valid_from": "2020-01-01", "valid_to": None,
           "evidence_id": "ev-1", "evidence_tier": "secondary_notice",
           "stable_id_verified": False, "effective_date_verified": False}
    rec.update(overrides)
    return rec


def _ca_candidate(**overrides):
    row = {"action_id": "a1", "scanner_record_eligible": False,
           "adjustment_eligible": False, "adjustment_factor_verified": False,
           "identity_verified": False, "production_authorized": False,
           "identity_resolution_status":
               "unresolved_missing_symbol_or_effective_date",
           "symbol": "NABIL"}
    row.update(overrides)
    return row


def _admission_manifest(entries=None, **overrides):
    doc = {"schema_version": "authenticated_admission_manifest.v1",
           "policy_version": "p150.authorization.v1",
           "stamp": "2026-12-01",
           "status": ("AUTHORIZED_ADMISSIONS_PRESENT" if entries
                      else "NO_AUTHORIZED_ADMISSIONS"),
           "admitted_records": 0, "production_activation": False,
           "admissions": entries or [], "rejected_admissions": []}
    doc.update(overrides)
    return doc


def _resolution_manifest(entries=None, **overrides):
    doc = {"schema_version": "quarantine_resolution_manifest.v1",
           "policy_version": "p150.authorization.v1",
           "stamp": "2026-12-01",
           "status": ("AUTHORIZED_RESOLUTIONS_PRESENT" if entries
                      else "NO_AUTHORIZED_RESOLUTIONS"),
           "admitted_records": 0, "production_activation": False,
           "resolutions": entries or [], "rejected_resolutions": []}
    doc.update(overrides)
    return doc


def _bundle_fixture(root: Path, **overrides):
    """Build a minimal valid bundle + artifact files under root."""
    sm_records = [_sm_record(), _sm_record(sid="132", symbol="HAL",
                                           valid_from="2019-05-01")]
    sm_payload = {"schema_version": "scanner_security_master.v1",
                  "admitted_records": 0, "production_activation": False,
                  "record_count": len(sm_records), "records": sm_records,
                  "status": "review_only"}
    sm_path = _write(root / "evidence" / "scanner_security_master.json",
                     sm_payload)
    ca_payload = {"schema_version": "scanner_corporate_actions.v1",
                  "admitted_records": 0, "production_activation": False,
                  "candidate_count": 1, "scanner_record_count": 0,
                  "adjustment_eligible_count": 0, "status": "review_only",
                  "candidates": [_ca_candidate()]}
    ca_path = _write(root / "evidence" / "scanner_corporate_actions.json",
                     ca_payload)
    adm_path = _write(root / "evidence" / "admission_manifest.json",
                      _admission_manifest())
    res_path = _write(root / "evidence" / "resolution_manifest.json",
                      _resolution_manifest())
    artifact = lambda kind, path, **kw: dict(
        {"kind": kind, "path": str(path.relative_to(root)),
         "sha256": _sha(path), "schema_version": "1.0",
         "status": "review_only"}, **kw)
    artifacts = [
        artifact("security_master_export", sm_path,
                 record_count=2),
        artifact("corporate_action_candidates", ca_path,
                 record_count=1),
        artifact("authenticated_admission_manifest", adm_path),
        artifact("quarantine_resolution_manifest", res_path),
        artifact("quarantine_partition",
                 _write(root / "quarantine" / "q.csv",
                        "symbol,trade_date\nNABIL,2020-01-01\n"),
                 record_count=1, status="quarantined"),
    ]
    bundle = {
        "schema_version": "scanner_reference_bundle.v1",
        "bundle_version": "scanner_reference_bundle.v1",
        "admitted_records": 0, "production_activation": False,
        "stamp": "2026-12-01",
        "generated_by": "test",
        "artifacts": artifacts,
        "adapters": {
            "security_master": {"status": "review_only",
                                "admitted_records": 0,
                                "production_activation": False},
            "corporate_actions": {
                "status": "review_only", "admitted_records": 0,
                "production_activation": False, "candidate_count": 1,
                "scanner_record_count": 0, "adjustment_eligible_count": 0,
                "candidates": [_ca_candidate()]},
            "authenticated_admission": {
                "status": "NO_AUTHORIZED_ADMISSIONS",
                "admitted_records": 0, "production_activation": False},
            "quarantine_resolution": {
                "status": "NO_AUTHORIZED_RESOLUTIONS",
                "admitted_records": 0, "production_activation": False},
            "sector_membership": {"status": "unavailable",
                                  "reason": "no_canonical_source",
                                  "admitted_records": 0,
                                  "production_activation": False},
            "broker_identities": {"status": "unavailable",
                                  "reason": "no_verified_registry",
                                  "admitted_records": 0,
                                  "production_activation": False},
            "quarantine": {"status": "quarantined", "admitted_records": 0},
            "source_rights": {"status": "review_only",
                              "admitted_records": 0,
                              "production_activation": False,
                              "entries": [{"admission_allowed": False,
                                           "rights_cleared": False}]},
            "release_gate": {"status": "review_only",
                             "admitted_records": 0,
                             "production_activation": False,
                             "canonical_security_master_admission": False},
        },
    }
    for key, value in overrides.items():
        if key == "adapters":
            bundle["adapters"].update(value)
        else:
            bundle[key] = value
    path = _write(root / "evidence" / "scanner_reference_bundle.json", bundle)
    return path, bundle


class ConsumeTests(unittest.TestCase):
    def _consume(self, root: Path, bundle_path: Path, **kw):
        return consume(bundle_path,
                       expected_sha256=_sha(bundle_path),
                       bundle_root=root, admitted=kw.get("admitted"))

    def test_valid_bundle_emits_review_only_master(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, _ = _bundle_fixture(root)
            records, report, errors = self._consume(root, path)
            self.assertEqual(errors, [])
            self.assertEqual(len(records), 2)
            self.assertTrue(all(not r["stable_id_verified"]
                                and not r["effective_date_verified"]
                                for r in records))
            self.assertEqual(report["adapters"]["sector_membership"]
                             ["status"], "unavailable")
            self.assertEqual(report["adapters"]["corporate_actions"]
                             ["emitted"], False)
            self.assertEqual(report["artifacts_verified"], 5)

    def test_bundle_sha256_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, _ = _bundle_fixture(root)
            records, report, errors = consume(
                path, expected_sha256="0" * 64, bundle_root=root,
                admitted=None)
            self.assertIsNone(records)
            self.assertTrue(errors)

    def test_envelope_violations_rejected(self):
        for overrides in (
                {"admitted_records": 1},
                {"production_activation": True},
                {"schema_version": "other.v1"},
        ):
            with self.subTest(overrides=overrides), \
                    tempfile.TemporaryDirectory() as td:
                root = Path(td)
                path, _ = _bundle_fixture(root, **overrides)
                records, _, errors = self._consume(root, path)
                self.assertIsNone(records)
                self.assertTrue(errors)

    def test_artifact_digest_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, bundle = _bundle_fixture(root)
            sm = root / "evidence" / "scanner_security_master.json"
            sm.write_text(sm.read_text() + " ")
            records, _, errors = self._consume(root, path)
            self.assertIsNone(records)
            self.assertTrue(any("sha256" in e for e in errors))

    def test_artifact_path_escape_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, bundle = _bundle_fixture(root)
            bundle["artifacts"][0]["path"] = "../outside.json"
            _write(root / "evidence" / "scanner_reference_bundle.json", bundle)
            records, _, errors = self._consume(root, path)
            self.assertIsNone(records)
            self.assertTrue(any("escapes" in e for e in errors))

    def test_security_master_flags_never_production_authorization(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, bundle = _bundle_fixture(root)
            # Tamper: rewrite the SM artifact with a flagged record and
            # re-pin its digest inside the bundle (bundle sha recomputed
            # by _consume at call time).
            sm_path = root / "evidence" / "scanner_security_master.json"
            sm_payload = json.loads(sm_path.read_text())
            sm_payload["records"][0]["stable_id_verified"] = True
            sm_payload["record_count"] = len(sm_payload["records"])
            _write(sm_path, sm_payload)
            new_sha = _sha(sm_path)
            for a in bundle["artifacts"]:
                if a["kind"] == "security_master_export":
                    a["sha256"] = new_sha
            _write(root / "evidence" / "scanner_reference_bundle.json",
                   bundle)
            records, _, errors = self._consume(root, path)
            self.assertIsNone(records)
            self.assertTrue(any("verification flags" in e
                                for e in errors))

    def test_corporate_action_eligible_candidate_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bad = _ca_candidate(scanner_record_eligible=True)
            path, bundle = _bundle_fixture(
                root, adapters={"corporate_actions": {
                    "status": "review_only", "admitted_records": 0,
                    "production_activation": False, "candidate_count": 1,
                    "scanner_record_count": 0, "adjustment_eligible_count": 0,
                    "candidates": [bad]}})
            records, _, errors = self._consume(root, path)
            self.assertIsNone(records)
            self.assertTrue(any("ineligible" in e for e in errors))

    def test_sector_and_broker_must_be_unavailable(self):
        for name in ("sector_membership", "broker_identities"):
            with self.subTest(name=name), \
                    tempfile.TemporaryDirectory() as td:
                root = Path(td)
                path, _ = _bundle_fixture(
                    root, adapters={name: {"status": "review_only",
                                           "admitted_records": 0,
                                           "production_activation": False}})
                records, _, errors = self._consume(root, path)
                self.assertIsNone(records)
                self.assertTrue(any(name in e for e in errors))

    def test_source_rights_admission_allowed_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, _ = _bundle_fixture(
                root, adapters={"source_rights": {
                    "status": "review_only", "admitted_records": 0,
                    "production_activation": False,
                    "entries": [{"admission_allowed": True,
                                 "rights_cleared": True}]}})
            records, _, errors = self._consume(root, path)
            self.assertIsNone(records)
            self.assertTrue(any("rights" in e for e in errors))

    def test_release_gate_canonical_admission_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, _ = _bundle_fixture(
                root, adapters={"release_gate": {
                    "status": "review_only", "admitted_records": 0,
                    "production_activation": False,
                    "canonical_security_master_admission": True}})
            records, _, errors = self._consume(root, path)
            self.assertIsNone(records)
            self.assertTrue(any("canonical_security_master_admission" in e
                                for e in errors))

    def test_artifacts_parsed_from_verified_bytes_single_read(self):
        """TOCTOU regression: each artifact file is read exactly once —
        the bytes that were digest-verified are the bytes parsed, with
        no reopen/substitution window."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, _ = _bundle_fixture(root)
            reads = {}
            real_read = Path.read_bytes

            def counting_read(self, *a, **kw):
                if self.name == "scanner_security_master.json":
                    reads[self] = reads.get(self, 0) + 1
                return real_read(self, *a, **kw)

            with mock.patch.object(Path, "read_bytes", counting_read):
                records, report, errors = self._consume(root, path)
            self.assertEqual(errors, [])
            self.assertEqual(len(records), 2)
            self.assertEqual(list(reads.values()), [1])

    def test_admission_manifest_cannot_upgrade_bundle_records(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, _ = _bundle_fixture(root)
            adm = root / "adm.json"
            adm.write_text(json.dumps({"admitted_security_ids": ["131"]}))
            records, report, errors = consume(
                path, expected_sha256=_sha(path), bundle_root=root,
                admitted={"131"})
            self.assertEqual(errors, [])
            self.assertEqual(report["admitted_matches_in_bundle"], 1)
            flagged = [r for r in records
                       if r["stable_id_verified"]
                       or r["effective_date_verified"]]
            self.assertEqual(flagged, [])


class MainTests(unittest.TestCase):
    def test_main_writes_outputs_and_report(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, _ = _bundle_fixture(root)
            out = root / "out"
            self.assertEqual(main([
                "--bundle", str(path),
                "--expected-sha256", _sha(path),
                "--bundle-root", str(root),
                "--output-dir", str(out)]), 0)
            emitted = json.loads(
                (out / "security_master.review-only.json").read_text())
            self.assertEqual(len(emitted), 2)
            self.assertTrue((out / "consumer_report.json").is_file())

    def test_main_failure_preserves_previous_artifact(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, _ = _bundle_fixture(root)
            out = root / "out"
            out.mkdir()
            prev = out / "security_master.review-only.json"
            prev.write_text('[{"previous": "valid"}]')
            # Corrupt the bundle file after computing nothing: pass a wrong sha.
            self.assertEqual(main([
                "--bundle", str(path),
                "--expected-sha256", "0" * 64,
                "--bundle-root", str(root),
                "--output-dir", str(out)]), 1)
            self.assertEqual(prev.read_text(), '[{"previous": "valid"}]')
            self.assertTrue((out / "consumer_report.json").is_file())

    def _argv(self, path, root, out, **extra):
        argv = ["--bundle", str(path),
                "--expected-sha256", _sha(path),
                "--bundle-root", str(root),
                "--output-dir", str(out)]
        for k, v in extra.items():
            argv += [f"--{k.replace('_', '-')}", str(v)]
        return argv

    def test_output_dir_is_regular_file_rejected(self):
        """QA-A9-01: file supplied as --output-dir -> controlled exit 2,
        never NotADirectoryError."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, _ = _bundle_fixture(root)
            blocker = root / "blocker"
            blocker.write_text("not a directory")
            self.assertEqual(main(self._argv(path, root, blocker)), 2)
            self.assertEqual(blocker.read_text(), "not a directory")
            self.assertFalse((root / "consumer_report.json").exists())

    def test_output_dir_parent_is_regular_file_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, _ = _bundle_fixture(root)
            blocker = root / "blocker"
            blocker.write_text("x")
            self.assertEqual(
                main(self._argv(path, root, blocker / "nested" / "out")),
                2)

    def test_output_dir_missing_parents_created(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, _ = _bundle_fixture(root)
            out = root / "a" / "b" / "out"
            self.assertEqual(main(self._argv(path, root, out)), 0)
            self.assertTrue(
                (out / "security_master.review-only.json").is_file())

    def test_output_dir_unwritable_fails_controlled(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, _ = _bundle_fixture(root)
            out = root / "out"
            out.mkdir()
            out.chmod(0o555)
            try:
                rc = main(self._argv(path, root, out))
            finally:
                out.chmod(0o755)
            self.assertIn(rc, (1, 2))
            # no partial artifacts may remain
            self.assertFalse(
                (out / "security_master.review-only.json").exists())

    def test_output_file_name_collision_is_controlled(self):
        """A directory squatting on an emitted filename must fail
        cleanly, not traceback."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, _ = _bundle_fixture(root)
            out = root / "out"
            out.mkdir()
            (out / "security_master.review-only.json").mkdir()
            self.assertEqual(main(self._argv(path, root, out)), 1)

    def test_report_path_collides_with_emitted_artifact(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, _ = _bundle_fixture(root)
            out = root / "out"
            report = out / "consumer_report.json"
            self.assertEqual(
                main(self._argv(path, root, out, report=report)), 2)
            self.assertFalse(out.exists()
                             and any(out.iterdir()))

    def test_report_symlink_loop_does_not_escape_path_guard(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, _ = _bundle_fixture(root)
            out = root / "out"
            report = root / "report-loop"
            try:
                report.symlink_to(report)
            except (OSError, NotImplementedError):
                self.skipTest("symlink creation unavailable")
            rc = main(self._argv(path, root, out, report=report))
            self.assertIn(rc, (0, 1))

    def test_failed_write_leaves_no_tmp_files(self):
        """Interrupted/failed atomic writes clean up .tmp-* siblings."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path, _ = _bundle_fixture(root)
            out = root / "out"
            out.mkdir()
            (out / "security_master.review-only.json").mkdir()
            self.assertEqual(main(self._argv(path, root, out)), 1)
            leftovers = [p.name for p in out.iterdir()
                         if ".tmp-" in p.name]
            self.assertEqual(leftovers, [])


if __name__ == "__main__":
    unittest.main()

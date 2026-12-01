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
           "symbol": "NABIL"}
    row.update(overrides)
    return row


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
    artifact = lambda kind, path, **kw: dict(
        {"kind": kind, "path": str(path.relative_to(root)),
         "sha256": _sha(path), "schema_version": "1.0",
         "status": "review_only"}, **kw)
    artifacts = [
        artifact("security_master_export", sm_path,
                 record_count=2),
        artifact("corporate_action_candidates", ca_path,
                 record_count=1),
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
            self.assertEqual(report["artifacts_verified"], 3)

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
            sm_path = root / "evidence" / "scanner_security_master.json"
            sm_payload = {"schema_version": "scanner_security_master.v1",
                          "admitted_records": 0,
                          "production_activation": False,
                          "record_count": 1,
                          "records": [_sm_record(stable_id_verified=True)],
                          "status": "review_only"}
            _write(sm_path, sm_payload)
            ca_path = _write(root / "evidence" / "ca.json",
                             {"candidates": [_ca_candidate()]})
            bundle = {
                "schema_version": "scanner_reference_bundle.v1",
                "bundle_version": "scanner_reference_bundle.v1",
                "admitted_records": 0, "production_activation": False,
                "stamp": "2026-12-01", "generated_by": "test",
                "artifacts": [
                    {"kind": "security_master_export",
                     "path": "evidence/scanner_security_master.json",
                     "sha256": _sha(sm_path), "record_count": 1},
                    {"kind": "corporate_action_candidates",
                     "path": "evidence/ca.json", "sha256": _sha(ca_path),
                     "record_count": 1},
                ],
                "adapters": {
                    "security_master": {"status": "review_only",
                                        "admitted_records": 0,
                                        "production_activation": False},
                    "corporate_actions": {
                        "status": "review_only", "admitted_records": 0,
                        "production_activation": False, "candidate_count": 1,
                        "scanner_record_count": 0,
                        "adjustment_eligible_count": 0,
                        "candidates": [_ca_candidate()]},
                    "sector_membership": {"status": "unavailable",
                                          "admitted_records": 0,
                                          "production_activation": False},
                    "broker_identities": {"status": "unavailable",
                                          "admitted_records": 0,
                                          "production_activation": False},
                    "quarantine": {"status": "quarantined",
                                   "admitted_records": 0},
                    "source_rights": {"status": "review_only",
                                      "admitted_records": 0,
                                      "production_activation": False,
                                      "entries": []},
                    "release_gate": {"status": "review_only",
                                     "admitted_records": 0,
                                     "production_activation": False,
                                     "canonical_security_master_admission":
                                         False},
                },
            }
            path = _write(root / "evidence" / "bundle.json", bundle)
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


if __name__ == "__main__":
    unittest.main()

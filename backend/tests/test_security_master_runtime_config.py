import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from build_security_master_runtime_config import (
    build, convert_row, load_admission, load_admission_manifest, main)
import p150_approval

COLUMNS = ["security_id", "symbol", "isin", "instrument_type",
           "permitted_to_trade", "active_status",
           "classification_trading_start_date", "lifecycle_valid_from",
           "lifecycle_valid_to", "lifecycle_evidence_status",
           "lifecycle_evidence_uri", "first_executed_trade_date",
           "lifecycle_event_count"]

ADMITTED_ALL = {"131", "132", "133"}


def _row(**overrides):
    base = {c: "" for c in COLUMNS}
    base.update({
        "security_id": "131", "symbol": "NABIL", "isin": "NPE025A00004",
        "instrument_type": "equity", "permitted_to_trade": "Y",
        "active_status": "A", "classification_trading_start_date": "2007-07-25",
        "lifecycle_valid_from": "", "lifecycle_valid_to": "",
        "lifecycle_evidence_status": "unverified",
        "lifecycle_evidence_uri": "", "first_executed_trade_date": "",
        "lifecycle_event_count": "0"})
    base.update(overrides)
    return base


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ConvertRowTests(unittest.TestCase):
    def test_unverified_row_never_sets_verification_flags(self):
        record, errors = convert_row(_row(), line=2, admitted=ADMITTED_ALL)
        self.assertEqual(errors, [])
        self.assertEqual(record["evidence_tier"], "current_snapshot_only")
        self.assertFalse(record["stable_id_verified"])
        self.assertFalse(record["effective_date_verified"])
        self.assertEqual(record["valid_from"], "2007-07-25")

    def test_primary_verified_row_sets_both_flags_when_admitted(self):
        record, errors = convert_row(_row(
            lifecycle_evidence_status="verified_primary_notice",
            lifecycle_valid_from="2020-01-01",
            lifecycle_evidence_uri="https://nepalstock.example/classification"),
            line=2, admitted=ADMITTED_ALL)
        self.assertEqual(errors, [])
        self.assertEqual(record["evidence_tier"], "primary_nepse_notice")
        self.assertTrue(record["stable_id_verified"])
        self.assertTrue(record["effective_date_verified"])
        self.assertEqual(record["valid_from"], "2020-01-01")

    def test_PA01_csv_assertion_alone_cannot_verify_without_admission(self):
        # Same primary-evidence row but the security_id is NOT admitted.
        record, errors = convert_row(_row(
            security_id="999", symbol="OTH",
            lifecycle_evidence_status="verified_primary_notice",
            lifecycle_valid_from="2020-01-01",
            lifecycle_evidence_uri="https://nepalstock.example/x"),
            line=2, admitted=ADMITTED_ALL)
        self.assertEqual(errors, [])
        self.assertEqual(record["evidence_tier"], "primary_nepse_notice")
        self.assertFalse(record["stable_id_verified"])
        self.assertFalse(record["effective_date_verified"])
        # And with no admission manifest at all, nothing verifies either.
        record, errors = convert_row(_row(
            lifecycle_evidence_status="verified_primary_notice",
            lifecycle_valid_from="2020-01-01",
            lifecycle_evidence_uri="https://nepalstock.example/x"),
            line=2, admitted=None)
        self.assertEqual(errors, [])
        self.assertFalse(record["stable_id_verified"])
        self.assertFalse(record["effective_date_verified"])

    def test_primary_status_without_valid_from_keeps_date_unverified(self):
        record, errors = convert_row(_row(
            lifecycle_evidence_status="verified_primary_notice",
            lifecycle_evidence_uri="https://nepalstock.example/x"),
            line=2, admitted=ADMITTED_ALL)
        self.assertEqual(errors, [])
        self.assertTrue(record["stable_id_verified"])
        self.assertFalse(record["effective_date_verified"])

    def test_secondary_rows_cannot_claim_verification(self):
        for status, tier in (
                ("verified_secondary_notice", "secondary_notice"),
                ("verified_secondary_first_trade_archive_match",
                 "secondary_first_trade_archive_match")):
            record, errors = convert_row(_row(
                lifecycle_evidence_status=status,
                lifecycle_valid_from="2019-05-01",
                lifecycle_evidence_uri="https://example.invalid/notice"),
                line=2, admitted=ADMITTED_ALL)
            self.assertEqual(errors, [])
            self.assertEqual(record["evidence_tier"], tier)
            self.assertFalse(record["stable_id_verified"])
            self.assertFalse(record["effective_date_verified"])

    def test_PA02_malformed_dates_rejected_not_unrestricted(self):
        for overrides in (
                {"lifecycle_valid_from": "20/01/2020"},
                {"lifecycle_valid_from": "2020-13-45"},
                {"lifecycle_valid_to": "not-a-date"},
                {"lifecycle_valid_from": "",
                 "classification_trading_start_date": "01-02-2020"},
        ):
            with self.subTest(overrides=overrides):
                record, errors = convert_row(_row(**overrides), line=2,
                                             admitted=ADMITTED_ALL)
                self.assertIsNone(record)
                self.assertTrue(errors)

    def test_PA08_security_id_must_be_canonical_positive_integer(self):
        for bad in ("007", "+131", "131.0", "0", "-5", "abc", ""):
            with self.subTest(bad=bad):
                record, errors = convert_row(_row(security_id=bad), line=2,
                                             admitted=ADMITTED_ALL)
                self.assertIsNone(record)
                self.assertTrue(errors)
        record, errors = convert_row(_row(security_id="131"), line=2,
                                     admitted=ADMITTED_ALL)
        self.assertEqual(errors, [])
        self.assertEqual(record["security_id"], "131")
        # Surrounding whitespace is normalized, not rejected.
        record, errors = convert_row(_row(security_id=" 131 "), line=2,
                                     admitted=ADMITTED_ALL)
        self.assertEqual(errors, [])
        self.assertEqual(record["security_id"], "131")

    def test_unmapped_values_fail_closed(self):
        for overrides in (
                {"active_status": "X"},
                {"instrument_type": "warrant"},
                {"lifecycle_evidence_status": "made_up"},
                {"lifecycle_valid_from": "2020-01-01",
                 "lifecycle_valid_to": "2019-01-01"},
        ):
            with self.subTest(overrides=overrides):
                record, errors = convert_row(_row(**overrides), line=2,
                                             admitted=ADMITTED_ALL)
                self.assertIsNone(record)
                self.assertTrue(errors)


class LoadAdmissionTests(unittest.TestCase):
    def test_valid_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "adm.json"
            path.write_text(json.dumps({"admitted_security_ids": ["131", "7"]}))
            admitted, errors = load_admission(path)
            self.assertEqual(errors, [])
            self.assertEqual(admitted, {"131", "7"})

    def test_malformed_manifest_fails(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "adm.json"
            for payload in ("not json", "[1,2]",
                            {"admitted_security_ids": "131"},
                            {"admitted_security_ids": ["007"]},
                            {"admitted_security_ids": [0]}):
                path.write_text(payload if isinstance(payload, str)
                                else json.dumps(payload))
                admitted, errors = load_admission(path)
                self.assertIsNone(admitted)
                self.assertTrue(errors)


class BuildTests(unittest.TestCase):
    def _write_csv(self, path: Path, rows):
        with path.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(rows)

    def _build(self, src: Path, rows, admitted=ADMITTED_ALL):
        self._write_csv(src, rows)
        return build(src, expected_sha256=_sha(src), admitted=admitted)

    def test_build_emits_valid_records_and_report(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "master.csv"
            records, report, sha = self._build(src, [
                _row(security_id="131", symbol="AAA",
                     lifecycle_evidence_status="verified_primary_notice",
                     lifecycle_valid_from="2020-01-01",
                     lifecycle_evidence_uri="https://nepalstock.example/1"),
                _row(security_id="132", symbol="BBB"),
            ])
            self.assertIsNotNone(records)
            self.assertEqual(len(records), 2)
            self.assertEqual(report["error_count"], 0)
            self.assertEqual(report["record_count"], 2)
            self.assertEqual(len(sha), 64)
            self.assertEqual(report["admitted_records"], 0)
            self.assertEqual(report["stable_id_verified_count"], 1)

    def test_PA05_wrong_expected_sha256_rejects_input(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "master.csv"
            self._write_csv(src, [_row()])
            records, report, _ = build(src, expected_sha256="0" * 64,
                                       admitted=ADMITTED_ALL)
            self.assertIsNone(records)
            self.assertEqual(report["error_count"], 1)
            self.assertIn("sha256", report["errors"][0])

    def test_PA07_empty_export_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "master.csv"
            # Header-only CSV -> zero records.
            with src.open("w", newline="") as handle:
                csv.DictWriter(handle, fieldnames=COLUMNS).writeheader()
            records, report, _ = build(src, expected_sha256=_sha(src),
                                       admitted=ADMITTED_ALL)
            self.assertIsNone(records)
            self.assertTrue(any("empty" in e for e in report["errors"]))

    def test_PA03_duplicate_security_id_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "master.csv"
            records, report, _ = self._build(src, [
                _row(security_id="1", symbol="AAA"),
                _row(security_id="1", symbol="BBB"),
            ])
            self.assertIsNone(records)
            self.assertTrue(any("duplicate" in e for e in report["errors"]))

    def test_PA03_overlapping_conflicting_identity_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "master.csv"
            # Same symbol, two security_ids, overlapping open-ended
            # intervals -> snapshot validation must reject.
            records, report, _ = self._build(src, [
                _row(security_id="1", symbol="DUP",
                     lifecycle_valid_from="2020-01-01"),
                _row(security_id="2", symbol="DUP",
                     lifecycle_valid_from="2021-01-01"),
            ])
            self.assertIsNone(records)
            self.assertTrue(any("invalid" in e or "overlap" in e
                                for e in report["errors"]))

    def test_input_parsed_from_verified_bytes_single_read(self):
        """TOCTOU regression: the CSV is read once; the digest-verified
        bytes are the bytes parsed."""
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "master.csv"
            self._write_csv(src, [_row()])
            sha = _sha(src)
            reads = []
            real_read = Path.read_bytes

            def counting_read(self, *a, **kw):
                if self == src:
                    reads.append(1)
                return real_read(self, *a, **kw)

            with mock.patch.object(Path, "read_bytes", counting_read):
                records, report, _ = build(src, expected_sha256=sha,
                                           admitted=ADMITTED_ALL)
            self.assertEqual(len(reads), 1)
            self.assertEqual(report["error_count"], 0)
            self.assertIsNotNone(records)

    def test_build_fails_closed_on_any_bad_row(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "master.csv"
            records, report, _ = self._build(src, [
                _row(security_id="1", symbol="AAA"),
                _row(security_id="2", symbol="BBB", active_status="X"),
            ])
            self.assertEqual(len(records), 1)
            self.assertEqual(report["error_count"], 1)


class MainTests(unittest.TestCase):
    def _setup(self, td: str, rows):
        tmp = Path(td)
        src = tmp / "master.csv"
        with src.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        return src, _sha(src)

    def test_main_writes_json_and_report(self):
        with tempfile.TemporaryDirectory() as td:
            src, sha = self._setup(td, [_row()])
            out = Path(td) / "out.json"
            report_path = Path(td) / "report.json"
            self.assertEqual(main(["--input", str(src),
                                   "--expected-sha256", sha,
                                   "--output", str(out),
                                   "--report", str(report_path)]), 0)
            payload = json.loads(out.read_text())
            self.assertEqual(len(payload), 1)
            self.assertEqual(payload[0]["symbol"], "NABIL")
            self.assertTrue(report_path.is_file())

    def test_main_rejects_sha_mismatch_and_preserves_existing_output(self):
        with tempfile.TemporaryDirectory() as td:
            src, _ = self._setup(td, [_row()])
            out = Path(td) / "out.json"
            out.write_text('[{"previous": "valid"}]')
            self.assertEqual(main(["--input", str(src),
                                   "--expected-sha256", "0" * 64,
                                   "--output", str(out)]), 1)
            # PA-06: previous artifact untouched on failure.
            self.assertEqual(out.read_text(), '[{"previous": "valid"}]')
            self.assertFalse(list(Path(td).glob("out.json.tmp-*")))

    def test_main_refuses_partial_export(self):
        with tempfile.TemporaryDirectory() as td:
            src, sha = self._setup(td, [_row(active_status="X")])
            out = Path(td) / "out.json"
            self.assertEqual(main(["--input", str(src),
                                   "--expected-sha256", sha,
                                   "--output", str(out)]), 1)
            self.assertFalse(out.exists())

    def test_main_requires_admission_sha256_when_admission_given(self):
        with tempfile.TemporaryDirectory() as td:
            src, sha = self._setup(td, [_row(
                lifecycle_evidence_status="verified_primary_notice",
                lifecycle_valid_from="2020-01-01",
                lifecycle_evidence_uri="https://nepalstock.example/x")])
            adm = Path(td) / "adm.json"
            adm.write_text(json.dumps({"admitted_security_ids": ["131"]}))
            out = Path(td) / "out.json"
            # Missing digest pin -> usage error.
            self.assertEqual(main(["--input", str(src),
                                   "--expected-sha256", sha,
                                   "--admission", str(adm),
                                   "--output", str(out)]), 2)
            # Wrong digest -> admission rejected.
            self.assertEqual(main(["--input", str(src),
                                   "--expected-sha256", sha,
                                   "--admission", str(adm),
                                   "--admission-sha256", "0" * 64,
                                   "--output", str(out)]), 1)
            self.assertFalse(out.exists())
            # Correct digest -> admitted identity verifies.
            self.assertEqual(main(["--input", str(src),
                                   "--expected-sha256", sha,
                                   "--admission", str(adm),
                                   "--admission-sha256", _sha(adm),
                                   "--output", str(out)]), 0)
            payload = json.loads(out.read_text())
            self.assertTrue(payload[0]["stable_id_verified"])

    def test_main_requires_expected_sha256_format(self):
        with tempfile.TemporaryDirectory() as td:
            src, _ = self._setup(td, [_row()])
            out = Path(td) / "out.json"
            self.assertEqual(main(["--input", str(src),
                                   "--expected-sha256", "xyz",
                                   "--output", str(out)]), 2)


def _admission_entry(**overrides):
    entry = {
        "security_id": "131", "symbol": "NABIL",
        "approved_lifecycle_interval": {
            "valid_from": "2019-01-01", "valid_to": "2030-12-31"},
        "evidence_ids": ["ev-master-1"],
        "source_artifact": {"path": "evidence/source.csv",
                            "sha256": "d" * 64},
        "decision_id": "dec-001",
        "independent_decision_id": "indec-001",
        "reviewer": "independent-reviewer",
        "decided_at": "2026-11-30T00:00:00+00:00",
        "policy_version": "p150.authorization.v1",
        "permitted_use": "security_master_identity",
        "authorization": "APPROVED",
        "independent_review": True,
    }
    entry.update(overrides)
    return entry


def _admission_manifest(entries, **overrides):
    doc = {
        "schema_version": "authenticated_admission_manifest.v1",
        "policy_version": "p150.authorization.v1",
        "admitted_records": 0,
        "production_activation": False,
        "status": "AUTHORIZED_ADMISSIONS_PRESENT" if entries
                  else "NO_AUTHORIZED_ADMISSIONS",
        "admissions": entries,
    }
    doc.update(overrides)
    return doc


_TEST_KEY = b"synthetic-admission-key-0123456789"
_TEST_AID, _TEST_KID = "auth-test", "key-test"


def _sign_admission(entry):
    bound, errs = p150_approval.normalize_admission_bound(entry)
    assert errs == [], errs
    entry["approval"] = {
        "authority_id": _TEST_AID, "key_id": _TEST_KID,
        "signature": p150_approval.compute_signature(
            p150_approval.ADMISSION_KIND, bound, _TEST_KEY,
            _TEST_AID, _TEST_KID)}
    return entry


def _approval_registry(tmp: Path) -> dict:
    doc = {"approval_authority_registry":
           "p150.approval_authorities.v1",
           "authorities": [{
               "authority_id": _TEST_AID, "key_id": _TEST_KID,
               "status": "active",
               "policy_versions": ["p150.authorization.v1"],
               "permitted_uses": ["*"]}]}
    path = tmp / "registry.json"
    path.write_text(json.dumps(doc))
    registry, errors = p150_approval.load_authority_registry(
        path, _sha(path))
    assert errors == []
    return registry


class AdmissionManifestV1Tests(unittest.TestCase):
    """T01/T03/T19: authenticated_admission_manifest.v1 consumer."""

    def _load(self, tmp: Path, doc) -> tuple:
        path = tmp / "adm.json"
        raw = json.dumps(doc).encode()
        path.write_bytes(raw)
        return load_admission_manifest(
            path, hashlib.sha256(raw).hexdigest(),
            approval_registry=_approval_registry(tmp),
            approval_key=_TEST_KEY)

    def test_valid_grant_authorizes_covered_interval(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            grants, report, errors = self._load(
                tmp, _admission_manifest([_sign_admission(
                    _admission_entry())]))
            self.assertEqual(errors, [])
            self.assertEqual(report["accepted"], 1)
            self.assertIn("131", grants)
            # convert_row sets flags only when the grant interval covers
            # the row lifecycle interval.
            record, errs = convert_row(_row(
                lifecycle_evidence_status="verified_primary_notice",
                lifecycle_valid_from="2020-01-01",
                lifecycle_valid_to="2025-01-01",
                lifecycle_evidence_uri="https://e/x"),
                line=2, admitted=grants)
            self.assertEqual(errs, [])
            self.assertTrue(record["stable_id_verified"])
            self.assertTrue(record["effective_date_verified"])
            self.assertEqual(record["admission_decision_ids"], ["dec-001"])

    def test_grant_not_covering_row_interval_yields_no_flags(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            entry = _sign_admission(_admission_entry(
                approved_lifecycle_interval={
                    "valid_from": "2019-01-01", "valid_to": "2021-01-01"}))
            grants, _, errors = self._load(
                tmp, _admission_manifest([entry]))
            self.assertEqual(errors, [])
            record, errs = convert_row(_row(
                lifecycle_evidence_status="verified_primary_notice",
                lifecycle_valid_from="2020-01-01",
                lifecycle_valid_to="2025-01-01",
                lifecycle_evidence_uri="https://e/x"),
                line=2, admitted=grants)
            self.assertEqual(errs, [])
            self.assertFalse(record["stable_id_verified"])
            self.assertFalse(record["effective_date_verified"])

    def test_research_scope_cannot_authorize_identity(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            for use in ("research_only", "exception_ledger_tier_a_research",
                        "release_gate_tier_a"):
                with self.subTest(permitted_use=use):
                    grants, report, errors = self._load(
                        tmp, _admission_manifest(
                            [_sign_admission(_admission_entry(
                                permitted_use=use))]))
                    self.assertIsNone(grants)
                    self.assertEqual(report["accepted"], 0)
                    self.assertTrue(any("research" in e or "permitted_use" in e
                                        for e in errors))

    def test_forged_and_invalid_entries_rejected(self):
        cases = [
            _admission_entry(security_id="SEC-NABIL"),       # non-canonical
            _admission_entry(authorization="PENDING"),
            _admission_entry(independent_review=False),
            _admission_entry(revoked_at="2026-12-01T00:00:00+00:00"),
            _admission_entry(superseded_by="dec-999"),
            _admission_entry(policy_version="p149.old"),
            _admission_entry(permitted_use="unrelated_scope"),
            _admission_entry(decided_at="2999-01-01T00:00:00+00:00"),
            _admission_entry(decided_at="2026-11-30"),  # naive timestamp
            _admission_entry(evidence_ids=[]),
            _admission_entry(source_artifact={"path": "../escape",
                                              "sha256": "d" * 64}),
            _admission_entry(approved_lifecycle_interval={
                "valid_from": "2030-01-01", "valid_to": "2020-01-01"}),
            _admission_entry(decision_id=""),
            _admission_entry(reviewer=""),
        ]
        for entry in cases:
            with self.subTest(entry=entry):
                with tempfile.TemporaryDirectory() as td:
                    tmp = Path(td)
                    try:
                        _sign_admission(entry)
                    except AssertionError:
                        pass  # unnormalizable entries stay unsigned
                    grants, report, errors = self._load(
                        tmp, _admission_manifest([entry]))
                    self.assertIsNone(grants)
                    self.assertEqual(report["accepted"], 0)
                    self.assertTrue(errors)

    def test_empty_manifest_is_valid_but_authorizes_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            grants, report, errors = self._load(
                tmp, _admission_manifest([]))
            self.assertEqual(errors, [])
            self.assertEqual(grants, {})
            self.assertEqual(report["accepted"], 0)

    def test_sha_mismatch_rejects_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            path = tmp / "adm.json"
            path.write_text(json.dumps(_admission_manifest(
                [_admission_entry()])))
            from build_security_master_runtime_config import (
                load_admission_manifest)
            grants, _, errors = load_admission_manifest(path, "0" * 64)
            self.assertIsNone(grants)
            self.assertTrue(errors)

    def test_main_detects_v1_schema_and_binds_grants(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src = tmp / "master.csv"
            with src.open("w", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=COLUMNS)
                writer.writeheader()
                writer.writerow(_row(
                    lifecycle_evidence_status="verified_primary_notice",
                    lifecycle_valid_from="2020-01-01",
                    lifecycle_valid_to="2025-01-01",
                    lifecycle_evidence_uri="https://e/x"))
            adm = tmp / "adm.json"
            adm.write_text(json.dumps(_admission_manifest(
                [_sign_admission(_admission_entry())])))
            reg = tmp / "registry.json"
            reg.write_text(json.dumps({
                "approval_authority_registry":
                "p150.approval_authorities.v1",
                "authorities": [{
                    "authority_id": _TEST_AID, "key_id": _TEST_KID,
                    "status": "active",
                    "policy_versions": ["p150.authorization.v1"],
                    "permitted_uses": ["*"]}]}))
            keyfile = tmp / "approval.key"
            keyfile.write_bytes(_TEST_KEY)
            out = tmp / "out.json"
            self.assertEqual(main([
                "--input", str(src), "--expected-sha256", _sha(src),
                "--admission", str(adm), "--admission-sha256", _sha(adm),
                "--approval-authorities", str(reg),
                "--approval-authorities-sha256", _sha(reg),
                "--approval-key-file", str(keyfile),
                "--output", str(out)]), 0)
            record = json.loads(out.read_text())[0]
            self.assertTrue(record["stable_id_verified"])
            self.assertTrue(record["effective_date_verified"])
            self.assertEqual(record["admission_decision_ids"],
                             ["dec-001"])


if __name__ == "__main__":
    unittest.main()

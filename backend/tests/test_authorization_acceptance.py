"""Authorization acceptance tests (consumer-side).

Reusability contract: these tests prove, with synthetic fixtures only,
that integrity verification alone can never produce production
authorization. They exercise the real provisioning adapters, the
runtime loader and the diagnostics boundary — no producer schemas are
assumed.
"""
import csv
import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import evidence_runtime_config as erc
from app import portfolio_evidence
from build_runtime_quarantine_ledger import convert as q_convert
from build_security_master_runtime_config import (
    build as sm_build, convert_row as sm_convert_row,
    load_admission as sm_load_admission, main as sm_main)

COLUMNS = ["security_id", "symbol", "isin", "instrument_type",
           "permitted_to_trade", "active_status",
           "classification_trading_start_date", "lifecycle_valid_from",
           "lifecycle_valid_to", "lifecycle_evidence_status",
           "lifecycle_evidence_uri", "first_executed_trade_date",
           "lifecycle_event_count"]


def _row(**overrides):
    base = {c: "" for c in COLUMNS}
    base.update({
        "security_id": "131", "symbol": "NABIL", "isin": "NPE025A00004",
        "instrument_type": "equity", "permitted_to_trade": "Y",
        "active_status": "A", "classification_trading_start_date": "2007-07-25",
        "lifecycle_evidence_status": "verified_primary_notice",
        "lifecycle_valid_from": "2020-01-01",
        "lifecycle_evidence_uri": "https://nepalstock.example/classification",
        "lifecycle_event_count": "0"})
    base.update(overrides)
    return base


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_master_csv(path: Path, rows):
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def _write_master_json(path: Path, records):
    path.write_text(json.dumps(records))
    return str(path)


def _master_record(**overrides):
    rec = {"security_id": "131", "symbol": "NABIL",
           "instrument_type": "equity", "status": "active",
           "valid_from": "2020-01-01", "valid_to": None,
           "evidence_id": "ev", "evidence_tier": "primary_nepse_notice",
           "stable_id_verified": True, "effective_date_verified": True}
    rec.update(overrides)
    return rec


def _env(**overrides):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("NEPSE_")}
    env.update(overrides)
    return env


class HashIntegrityIsNotAuthorizationTests(unittest.TestCase):
    """A correct SHA-256 pin authenticates bytes, not admission."""

    def test_correct_hash_without_admission_yields_zero_verified(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "master.csv"
            _write_master_csv(src, [_row()])
            records, report, _ = sm_build(
                src, expected_sha256=_sha(src), admitted=None)
            self.assertEqual(report["error_count"], 0)
            self.assertEqual(report["stable_id_verified_count"], 0)
            self.assertEqual(report["effective_date_verified_count"], 0)
            self.assertTrue(all(not r["stable_id_verified"]
                                for r in records))

    def test_flagged_json_without_provenance_pin_fails_closed(self):
        """AC-01: a hand-authored master with flags=true has no
        authenticated authorization path — without a pinned provenance
        sidecar the loader refuses it outright."""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            master = _write_master_json(tmp / "m.json",
                                        [_master_record()])
            with mock.patch.dict(os.environ, _env(
                    NEPSE_SECURITY_MASTER_JSON=master), clear=True):
                self.assertEqual(portfolio_evidence
                                 ._load_security_master(), [])
            # Pinned provenance pointing at a sidecar with no admission
            # digest -> flagged records cannot resolve.
            sidecar = tmp / "m.provenance.json"
            sidecar.write_text(json.dumps({
                "schema_version": "artifact_provenance.v1",
                "artifact_sha256": _sha(Path(master)),
                "admission_sha256": None}))
            with mock.patch.dict(os.environ, _env(
                    NEPSE_SECURITY_MASTER_JSON=master,
                    NEPSE_SECURITY_MASTER_PROVENANCE_JSON=str(sidecar),
                    NEPSE_SECURITY_MASTER_PROVENANCE_SHA256=_sha(sidecar)),
                    clear=True):
                self.assertEqual(portfolio_evidence
                                 ._load_security_master(), [])

    def test_wrong_provenance_digest_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            master = _write_master_json(tmp / "m.json",
                                        [_master_record()])
            sidecar = tmp / "p.json"
            sidecar.write_text("{}")
            with mock.patch.dict(os.environ, _env(
                    NEPSE_SECURITY_MASTER_JSON=master,
                    NEPSE_SECURITY_MASTER_PROVENANCE_JSON=str(sidecar),
                    NEPSE_SECURITY_MASTER_PROVENANCE_SHA256="0" * 64),
                    clear=True):
                self.assertEqual(portfolio_evidence
                                 ._load_security_master(), [])


class UnauthenticatedAssertionTests(unittest.TestCase):
    """Reviewer/CSV assertions alone never verify an identity."""

    def test_primary_claim_without_admission_manifest(self):
        record, errors = sm_convert_row(
            _row(), line=2, admitted=None)
        self.assertEqual(errors, [])
        self.assertFalse(record["stable_id_verified"])
        self.assertFalse(record["effective_date_verified"])

    def test_admission_for_wrong_scope_does_not_verify(self):
        # Manifest admits a different security_id.
        with tempfile.TemporaryDirectory() as td:
            adm = Path(td) / "adm.json"
            adm.write_text(json.dumps(
                {"admitted_security_ids": ["999"]}))
            admitted, errors = sm_load_admission(adm)
            self.assertEqual(errors, [])
            record, errors = sm_convert_row(_row(), line=2,
                                            admitted=admitted)
            self.assertEqual(errors, [])
            self.assertFalse(record["stable_id_verified"])

    def test_malformed_admission_manifest_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            adm = Path(td) / "adm.json"
            for payload in ("not json", ["131"],
                            {"admitted_security_ids": "131"},
                            {"admitted_security_ids": ["007"]}):
                adm.write_text(payload if isinstance(payload, str)
                               else json.dumps(payload))
                admitted, errors = sm_load_admission(adm)
                self.assertIsNone(admitted)
                self.assertTrue(errors)


class ScopeAndClassificationTests(unittest.TestCase):
    """Approval scope must match runtime use; research-only stays off."""

    def test_quarantine_requires_authorized_resolution(self):
        base = {"schema_version": "1.1",
                "source_audit": {
                    "generated_at_utc": "2026-11-28T00:00:00+00:00",
                    "mode": "test",
                    "source_audit_report_sha256": "c" * 64,
                    "repositories": {
                        "jaljala044/nepse-smc-data":
                            {"commit_sha": "a" * 40},
                        "jaljala044/nepse-history-starter":
                            {"commit_sha": "b" * 40}}},
                "counts": {"total_exception_records": 1},
                "exceptions": [{"exception_id": "e1", "symbol": "NABIL",
                                "trade_date": "2026-11-19",
                                "disposition": "quarantined_unresolved"}]}
        # Unknown/research dispositions abort the whole export.
        for bad in ("resolved_research_only", "resolved_bogus",
                    "reviewed_not_admitted", ""):
            ledger = json.loads(json.dumps(base))
            ledger["exceptions"][0]["disposition"] = bad
            runtime, _, errors = q_convert(ledger)
            self.assertIsNone(runtime, bad)
            self.assertTrue(errors)
        # Claimed-resolved dispositions are HELD quarantined unless a
        # resolution manifest binds the exception_id.
        for ok in ("resolved_with_nepse_field_evidence",
                   "resolved_with_user_authoritative_evidence"):
            ledger = json.loads(json.dumps(base))
            ledger["exceptions"][0]["disposition"] = ok
            runtime, report, errors = q_convert(ledger)
            self.assertEqual(errors, [])
            self.assertEqual(runtime["counts"]
                             ["total_exception_records"], 1)
            self.assertEqual(report["claimed_resolved_held_count"], 1)
            self.assertEqual(report["excluded_authorized_resolved_count"], 0)

    def test_diagnostics_classify_authorization_tiers(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            # Review-only artifact: flags all false.
            review = _write_master_json(
                tmp / "review.json",
                [_master_record(stable_id_verified=False,
                                effective_date_verified=False)])
            with mock.patch.dict(os.environ, _env(
                    NEPSE_SECURITY_MASTER_JSON=review), clear=True):
                result = erc.check_security_master()
                self.assertEqual(result["status"], "configured")
                self.assertEqual(result["authorization"], "review_only")
                self.assertEqual(result["verified_flag_count"], 0)
            # Flagged artifact without provenance pin: fails closed —
            # embedded flags alone never authorize (AC-01).
            flagged = _write_master_json(tmp / "flagged.json",
                                         [_master_record()])
            with mock.patch.dict(os.environ, _env(
                    NEPSE_SECURITY_MASTER_JSON=flagged), clear=True):
                result = erc.check_security_master()
                self.assertEqual(result["status"], "invalid")
            # Flagged artifact WITH a valid provenance pin resolves and
            # reports independently_authorized.
            prov = {
                "schema_version": "artifact_provenance.v1",
                "artifact_sha256": hashlib.sha256(
                    Path(flagged).read_bytes()).hexdigest(),
                "admission_sha256": "b" * 64,
                "admission_configured": True}
            prov_path = tmp / "flagged.provenance.json"
            prov_path.write_text(json.dumps(prov))
            with mock.patch.dict(os.environ, _env(
                    NEPSE_SECURITY_MASTER_JSON=flagged,
                    NEPSE_SECURITY_MASTER_PROVENANCE_JSON=str(prov_path),
                    NEPSE_SECURITY_MASTER_PROVENANCE_SHA256=hashlib.sha256(
                        prov_path.read_bytes()).hexdigest()),
                    clear=True):
                result = erc.check_security_master()
                self.assertEqual(result["status"], "configured")
                self.assertEqual(result["authorization"],
                                 "independently_authorized")
                self.assertEqual(result["verified_flag_count"], 1)


class MissingAuthorizationTests(unittest.TestCase):
    """Absent authorization keeps production verification disabled."""

    def test_no_admission_no_verified_identities_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src = tmp / "master.csv"
            _write_master_csv(src, [_row()])
            out = tmp / "master.json"
            rc = sm_main(["--input", str(src),
                          "--expected-sha256", _sha(src),
                          "--output", str(out)])
            self.assertEqual(rc, 0)
            records = json.loads(out.read_text())
            self.assertTrue(all(not r["stable_id_verified"]
                                for r in records))
            # Provenance sidecar exists and binds admission_sha256=null.
            prov = json.loads(
                (tmp / "master.json.provenance.json").read_text())
            self.assertEqual(prov["schema_version"],
                             "artifact_provenance.v1")
            self.assertIsNone(prov["admission_sha256"])
            self.assertEqual(prov["artifact_sha256"], _sha(out))
            # Under pinned provenance the flags-false artifact loads fine
            # and still resolves nothing verified.
            with mock.patch.dict(os.environ, _env(
                    NEPSE_SECURITY_MASTER_JSON=str(out),
                    NEPSE_SECURITY_MASTER_PROVENANCE_JSON=str(
                        tmp / "master.json.provenance.json"),
                    NEPSE_SECURITY_MASTER_PROVENANCE_SHA256=_sha(
                        tmp / "master.json.provenance.json")),
                    clear=True):
                loaded = portfolio_evidence._load_security_master()
                self.assertEqual(len(loaded), 1)
                self.assertFalse(loaded[0].stable_id_verified)


class RevocationAndExpiryTests(unittest.TestCase):
    """T06: revoked, superseded or expired authorizations cannot keep
    authorizing runtime decisions through stale cached artifacts."""

    def _flagged_master_with_sidecar(self, tmp: Path, **prov_overrides):
        master = _write_master_json(tmp / "m.json", [_master_record()])
        prov = {
            "schema_version": "artifact_provenance.v1",
            "artifact_sha256": _sha(Path(master)),
            "admission_sha256": "b" * 64,
            "admission_configured": True,
        }
        prov.update(prov_overrides)
        sidecar = tmp / "m.provenance.json"
        sidecar.write_text(json.dumps(prov))
        return master, sidecar

    def _env_for(self, master, sidecar):
        return _env(
            NEPSE_SECURITY_MASTER_JSON=master,
            NEPSE_SECURITY_MASTER_PROVENANCE_JSON=str(sidecar),
            NEPSE_SECURITY_MASTER_PROVENANCE_SHA256=_sha(sidecar))

    def test_revoked_superseded_and_expired_sidecars_fail_closed(self):
        cases = [
            {"revoked_at": "2026-12-01T00:00:00+00:00"},
            {"superseded_by": "dec-new"},
            {"status": "REVOKED"},
            {"status": "SUPERSEDED"},
            {"valid_until": "2020-01-01T00:00:00+00:00"},
            {"valid_until": "not-a-date"},
        ]
        for overrides in cases:
            with self.subTest(overrides=overrides), \
                    tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                master, sidecar = self._flagged_master_with_sidecar(
                    tmp, **overrides)
                with mock.patch.dict(
                        os.environ, self._env_for(master, sidecar),
                        clear=True):
                    self.assertEqual(
                        portfolio_evidence._load_security_master(), [])

    def test_future_valid_until_still_authorizes(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            master, sidecar = self._flagged_master_with_sidecar(
                tmp, valid_until="2999-01-01T00:00:00+00:00")
            with mock.patch.dict(
                    os.environ, self._env_for(master, sidecar),
                    clear=True):
                loaded = portfolio_evidence._load_security_master()
                self.assertEqual(len(loaded), 1)
                self.assertTrue(loaded[0].stable_id_verified)

    def test_diagnostics_report_precise_rejection_reason(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            master, sidecar = self._flagged_master_with_sidecar(
                tmp, revoked_at="2026-12-01T00:00:00+00:00")
            with mock.patch.dict(
                    os.environ, self._env_for(master, sidecar),
                    clear=True):
                result = erc.check_security_master()
                self.assertEqual(result["status"], "invalid")
                self.assertEqual(result["authorization"],
                                 "authorization_rejected")
                self.assertEqual(
                    result["authorization_reason"],
                    "authorization_rejected:revoked_or_superseded")

    def test_diagnostics_report_unavailable_without_pin(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            master = _write_master_json(tmp / "m.json",
                                        [_master_record()])
            with mock.patch.dict(os.environ, _env(
                    NEPSE_SECURITY_MASTER_JSON=master), clear=True):
                result = erc.check_security_master()
                self.assertEqual(result["status"], "invalid")
                self.assertEqual(result["authorization"],
                                 "authorization_unavailable")
                self.assertEqual(
                    result["authorization_reason"],
                    "authorization_unavailable:no_provenance_pin")


if __name__ == "__main__":
    unittest.main()

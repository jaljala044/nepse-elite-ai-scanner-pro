"""HMAC authorization trust-anchor tests (synthetic credentials only).

Proves the consumer never trusts asserted approval fields: missing
authorities, forged signatures, wrong keys, modified decisions,
revoked/inactive/expired authorities and wrong authorization scope all
fail closed. No real approval signing is performed.
"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import p150_approval as pa
from build_security_master_runtime_config import load_admission_manifest
from build_runtime_quarantine_ledger import load_resolutions

KEY = b"synthetic-test-key-0123456789"  # >=16 bytes, never a real secret
AID, KID = "auth-test-1", "key-test-1"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write(path: Path, doc) -> tuple[Path, str]:
    raw = json.dumps(doc, sort_keys=True).encode()
    path.write_bytes(raw)
    return path, hashlib.sha256(raw).hexdigest()


def _authority(**overrides):
    entry = {
        "authority_id": AID, "key_id": KID, "status": "active",
        "policy_versions": ["p150.authorization.v1"],
        "permitted_uses": ["*"],
    }
    entry.update(overrides)
    return entry


def _registry(tmp: Path, authorities=None) -> dict:
    doc = {"approval_authority_registry": "p150.approval_authorities.v1",
           "policy_version": "p150.authorization.v1",
           "authorities": [_authority()] if authorities is None
           else authorities}
    path, _ = _write(tmp / "registry.json", doc)
    registry, errors = pa.load_authority_registry(path, _sha(path))
    assert errors == []
    return registry


def _admission_entry(**overrides):
    entry = {
        "decision_id": "dec-1", "security_id": "131", "symbol": "NABIL",
        "approved_lifecycle_interval": {"valid_from": "2019-01-01",
                                        "valid_to": "2030-12-31"},
        "evidence_ids": ["ev-1"],
        "source_artifact": {"path": "evidence/src.csv",
                            "sha256": "d" * 64},
        "reviewer": "reviewer-a",
        "decided_at": "2026-11-30T00:00:00+00:00",
        "policy_version": "p150.authorization.v1",
        "permitted_use": "security_master_identity",
        "authorization": "APPROVED",
        "independent_review": True,
    }
    entry.update(overrides)
    return entry


def _sign_entry(entry, kind=pa.ADMISSION_KIND, key=KEY,
                aid=AID, kid=KID):
    """Sign the normalized bound exactly as the producer would."""
    bound, errors = (pa.normalize_admission_bound(entry)
                     if kind == pa.ADMISSION_KIND
                     else pa.normalize_quarantine_bound(entry))
    assert errors == [], errors
    entry["approval"] = {
        "authority_id": aid, "key_id": kid,
        "signature": pa.compute_signature(kind, bound, key, aid, kid)}
    return entry


def _manifest(entries, **overrides):
    doc = {
        "schema_version": "authenticated_admission_manifest.v1",
        "policy_version": "p150.authorization.v1",
        "admitted_records": 0, "production_activation": False,
        "status": "AUTHORIZED_ADMISSIONS_PRESENT" if entries
                  else "NO_AUTHORIZED_ADMISSIONS",
        "admissions": entries,
    }
    doc.update(overrides)
    return doc


def _load_admission(tmp: Path, doc, registry=None, key=KEY):
    path, sha = _write(tmp / "adm.json", doc)
    return load_admission_manifest(path, sha,
                                   approval_registry=registry,
                                   approval_key=key)


class ApprovalVerificationTests(unittest.TestCase):
    def test_valid_signed_decision_accepted(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            registry = _registry(tmp)
            entry = _sign_entry(_admission_entry())
            grants, report, errors = _load_admission(
                tmp, _manifest([entry]), registry=registry)
            self.assertEqual(errors, [])
            self.assertEqual(report["accepted"], 1)
            self.assertIn("131", grants)

    def test_missing_authority_registry_rejects(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            entry = _sign_entry(_admission_entry())
            grants, report, errors = _load_admission(
                tmp, _manifest([entry]), registry=None)
            self.assertIsNone(grants)
            self.assertEqual(report["accepted"], 0)
            self.assertTrue(any("untrusted_approval_authority" in e
                                for e in errors))

    def test_empty_registry_authorizes_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            registry = _registry(tmp, authorities=[])
            entry = _sign_entry(_admission_entry())
            grants, report, errors = _load_admission(
                tmp, _manifest([entry]), registry=registry)
            self.assertIsNone(grants)
            self.assertTrue(any("untrusted_approval_authority" in e
                                for e in errors))

    def test_missing_key_rejects(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            registry = _registry(tmp)
            entry = _sign_entry(_admission_entry())
            grants, _, errors = _load_admission(
                tmp, _manifest([entry]), registry=registry, key=None)
            self.assertIsNone(grants)
            self.assertTrue(any("missing_trusted_approval_key" in e
                                for e in errors))

    def test_forged_signature_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            registry = _registry(tmp)
            entry = _sign_entry(_admission_entry())
            entry["approval"]["signature"] = "hmac-sha256:" + "0" * 64
            grants, _, errors = _load_admission(
                tmp, _manifest([entry]), registry=registry)
            self.assertIsNone(grants)
            self.assertTrue(any("approval_signature_mismatch" in e
                                for e in errors))

    def test_wrong_key_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            registry = _registry(tmp)
            entry = _sign_entry(_admission_entry())
            grants, _, errors = _load_admission(
                tmp, _manifest([entry]), registry=registry,
                key=b"different-synthetic-key-999")
            self.assertIsNone(grants)
            self.assertTrue(any("approval_signature_mismatch" in e
                                for e in errors))

    def test_modified_decision_after_signing_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            registry = _registry(tmp)
            entry = _sign_entry(_admission_entry())
            entry["permitted_use"] = "valuation"  # tamper post-signature
            grants, _, errors = _load_admission(
                tmp, _manifest([entry]), registry=registry)
            self.assertIsNone(grants)
            self.assertTrue(any("approval_signature_mismatch" in e
                                for e in errors))

    def test_unsigned_decision_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            registry = _registry(tmp)
            grants, _, errors = _load_admission(
                tmp, _manifest([_admission_entry()]), registry=registry)
            self.assertIsNone(grants)
            self.assertTrue(any("missing_approval_attestation" in e
                                for e in errors))

    def test_revoked_inactive_expired_wrong_scope_authorities(self):
        cases = [
            _authority(status="suspended"),
            _authority(revoked_at="2026-12-01T00:00:00+00:00"),
            _authority(expires_at="2020-01-01T00:00:00+00:00"),
            _authority(not_before="2999-01-01T00:00:00+00:00"),
            _authority(policy_versions=["p149.old"]),
            _authority(permitted_uses=["ohlcv_consumption"]),
        ]
        for auth in cases:
            with self.subTest(auth=auth), \
                    tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                registry = _registry(tmp, authorities=[auth])
                entry = _sign_entry(_admission_entry())
                grants, _, errors = _load_admission(
                    tmp, _manifest([entry]), registry=registry)
                self.assertIsNone(grants)
                self.assertTrue(any("approval_authority" in e
                                    for e in errors), errors)

    def test_superseded_decision_id_never_authorizes(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            registry = _registry(tmp)
            old = _sign_entry(_admission_entry(decision_id="dec-old"))
            new = _sign_entry(_admission_entry(decision_id="dec-new",
                                               supersedes=["dec-old"]))
            doc = _manifest([old, new],
                            superseded_decision_ids=["dec-old"])
            grants, report, errors = _load_admission(
                tmp, doc, registry=registry)
            # A superseded decision_id inside `admissions` is a
            # manifest defect — fail closed rather than silently skip.
            self.assertIsNone(grants)
            self.assertTrue(any("superseded" in e for e in errors))

    def test_empty_manifest_needs_no_trust_anchor(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            grants, report, errors = _load_admission(
                tmp, _manifest([]), registry=None, key=None)
            self.assertEqual(errors, [])
            self.assertEqual(grants, {})


class QuarantineApprovalTests(unittest.TestCase):
    def _resolution(self, **overrides):
        entry = {
            "decision_id": "rdec-1",
            "independent_decision_id": "irdec-1",
            "quarantine_key": {"security_id": "2790", "symbol": "NABIL",
                               "trade_date": "2026-11-19",
                               "price_basis": "raw_close"},
            "original_exception": {"exception_id": "exc-1"},
            "supporting_evidence_ids": ["ev-1"],
            "source_artifact": {"path": "evidence/src.json",
                                "sha256": "e" * 64},
            "reviewer": "reviewer-a",
            "decided_at": "2026-11-30T00:00:00+00:00",
            "policy_version": "p150.authorization.v1",
            "permitted_use": "ohlcv_quarantine_release",
            "resolution": "RELEASE_FROM_QUARANTINE",
            "authorization": "APPROVED",
            "independent_review": True,
        }
        entry.update(overrides)
        return entry

    def _doc(self, entries, **overrides):
        doc = {
            "schema_version": "quarantine_resolution_manifest.v1",
            "policy_version": "p150.authorization.v1",
            "admitted_records": 0, "production_activation": False,
            "status": "AUTHORIZED_RESOLUTIONS_PRESENT" if entries
                      else "NO_AUTHORIZED_RESOLUTIONS",
            "resolutions": entries,
        }
        doc.update(overrides)
        return doc

    def _load(self, tmp: Path, doc, registry=None, key=KEY):
        path, sha = _write(tmp / "res.json", doc)
        return load_resolutions(path, sha, approval_registry=registry,
                                approval_key=key)

    def test_signed_resolution_accepted(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            registry = _registry(tmp)
            entry = _sign_entry(self._resolution(),
                                kind=pa.QUARANTINE_KIND)
            grants, report, errors = self._load(
                tmp, self._doc([entry]), registry=registry)
            self.assertEqual(errors, [])
            self.assertEqual(report["accepted"], 1)
            self.assertIn("exc-1", grants)

    def test_unsigned_resolution_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            registry = _registry(tmp)
            grants, report, errors = self._load(
                tmp, self._doc([self._resolution()]), registry=registry)
            self.assertIsNone(grants)
            self.assertTrue(any("missing_approval_attestation" in e
                                for e in errors))

    def test_forged_resolution_signature_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            registry = _registry(tmp)
            entry = _sign_entry(self._resolution(),
                                kind=pa.QUARANTINE_KIND)
            entry["approval"]["signature"] = "hmac-sha256:" + "f" * 64
            grants, _, errors = self._load(
                tmp, self._doc([entry]), registry=registry)
            self.assertIsNone(grants)
            self.assertTrue(any("approval_signature_mismatch" in e
                                for e in errors))

    def test_quarantine_key_requires_security_id_and_price_basis(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            registry = _registry(tmp)
            for bad_key in (
                    {"symbol": "NABIL", "trade_date": "2026-11-19"},
                    {"security_id": "2790", "symbol": "NABIL",
                     "trade_date": "2026-11-19"},
                    {"security_id": "abc", "symbol": "NABIL",
                     "trade_date": "2026-11-19", "price_basis": "x"}):
                with self.subTest(key=bad_key):
                    entry = self._resolution(quarantine_key=bad_key)
                    grants, _, errors = self._load(
                        tmp, self._doc([entry]), registry=registry)
                    self.assertIsNone(grants)
                    self.assertTrue(errors)


class RegistryAndKeyTests(unittest.TestCase):
    def test_registry_digest_pin_enforced(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            path, _ = _write(tmp / "reg.json",
                             {"approval_authority_registry":
                              "p150.approval_authorities.v1",
                              "authorities": []})
            registry, errors = pa.load_authority_registry(path, "0" * 64)
            self.assertIsNone(registry)
            self.assertTrue(errors)

    def test_registry_schema_marker_enforced(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            path, sha = _write(tmp / "reg.json",
                               {"authorities": []})
            registry, errors = pa.load_authority_registry(path, sha)
            self.assertIsNone(registry)
            self.assertTrue(any("schema marker" in e for e in errors))

    def test_key_file_inside_repo_rejected(self):
        inside = Path(__file__).resolve().parent.parent / "fake_key"
        inside.write_bytes(b"x" * 32)
        try:
            self.assertIsNone(pa.load_approval_key(str(inside)))
        finally:
            inside.unlink(missing_ok=True)

    def test_short_key_rejected_hex_key_decoded(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            short = tmp / "k"
            short.write_bytes(b"tiny")
            self.assertIsNone(pa.load_approval_key(str(short)))
            hexkey = tmp / "k64"
            hexkey.write_text("ab" * 32)
            self.assertEqual(pa.load_approval_key(str(hexkey)),
                             bytes.fromhex("ab" * 32))


if __name__ == "__main__":
    unittest.main()

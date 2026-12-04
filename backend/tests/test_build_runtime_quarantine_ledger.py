import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from build_runtime_quarantine_ledger import convert, main
from app import quarantine_guard
import p150_approval

REPOS = {
    "jaljala044/nepse-smc-data": {"commit_sha": "a" * 40},
    "jaljala044/nepse-history-starter": {"commit_sha": "b" * 40},
}
RESOLVED_OK = "resolved_with_nepse_field_evidence"
RESOLVED_OK2 = "resolved_with_user_authoritative_evidence"


def _ledger(exceptions, **overrides):
    ledger = {
        "schema_version": "1.1",
        "source_audit": {
            "generated_at_utc": "2026-11-28T00:00:00+00:00",
            "mode": "test",
            "source_audit_report_sha256": "c" * 64,
            "repositories": {k: dict(v) for k, v in REPOS.items()},
        },
        "counts": {"total_exception_records": len(exceptions)},
        "exceptions": exceptions,
    }
    ledger.update(overrides)
    return ledger


def _exc(**overrides):
    row = {"exception_id": "invalid_ohlc:r:s:1", "symbol": "NABIL",
           "trade_date": "2026-11-19", "disposition": "quarantined_unresolved"}
    row.update(overrides)
    return row


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _resolution(exc_id, symbol="NABIL", day="2026-11-19", **overrides):
    entry = {
        "original_exception": {"exception_id": exc_id},
        "quarantine_key": {"symbol": symbol, "trade_date": day,
                           "security_id": "2790",
                           "price_basis": "raw_close"},
        "supporting_evidence_ids": ["ev-1"],
        "source_artifact": {"path": "evidence/source.json",
                            "sha256": "d" * 64},
        "decision_id": "dec-1",
        "independent_decision_id": "indec-1",
        "reviewer": "reviewer-a",
        "decided_at": "2026-11-28T00:00:00+00:00",
        "policy_version": "p150.authorization.v1",
        "permitted_use": "ohlcv_quarantine_release",
        "resolution": "RELEASE_FROM_QUARANTINE",
        "authorization": "APPROVED",
        "independent_review": True,
    }
    entry.update(overrides)
    return entry


def _resolution_manifest(entries):
    return {
        "schema_version": "quarantine_resolution_manifest.v1",
        "policy_version": "p150.authorization.v1",
        "admitted_records": 0,
        "production_activation": False,
        "status": "AUTHORIZED_RESOLUTIONS_PRESENT" if entries
                  else "NO_AUTHORIZED_RESOLUTIONS",
        "resolutions": entries,
    }


_TEST_KEY = b"synthetic-resolution-key-0123456789"
_TEST_AID, _TEST_KID = "auth-test", "key-test"


def _sign_resolution(entry):
    bound, errs = p150_approval.normalize_quarantine_bound(entry)
    assert errs == [], errs
    entry["approval"] = {
        "authority_id": _TEST_AID, "key_id": _TEST_KID,
        "signature": p150_approval.compute_signature(
            p150_approval.QUARANTINE_KIND, bound, _TEST_KEY,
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


class ConvertTests(unittest.TestCase):
    def test_happy_path_produces_runtime_valid_ledger(self):
        # Without a resolution manifest, claimed-resolved dispositions
        # are held quarantined — names alone never release.
        runtime, report, errors = convert(_ledger([
            _exc(),
            _exc(exception_id="e2", symbol="hal", trade_date="2026-11-20"),
            _exc(exception_id="e3", disposition=RESOLVED_OK),
            _exc(exception_id="e4", disposition=RESOLVED_OK2),
        ]))
        self.assertEqual(errors, [])
        self.assertEqual(report["carried_count"], 4)
        self.assertEqual(report["claimed_resolved_held_count"], 2)
        self.assertEqual(report["excluded_authorized_resolved_count"], 0)
        self.assertEqual(runtime["schema_version"], "1.0")
        self.assertEqual(runtime["counts"]["total_exception_records"], 4)
        held = {r["exception_id"] for r in runtime["exceptions"]}
        self.assertEqual(held, {"invalid_ohlc:r:s:1", "e2", "e3", "e4"})
        # The emitted ledger must pass the real runtime validator.
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "q.json"
            payload = json.dumps(runtime, indent=2, sort_keys=True) + "\n"
            path.write_text(payload)
            keys = quarantine_guard.quarantine_keys(
                path, hashlib.sha256(payload.encode()).hexdigest())
        self.assertEqual(len(keys), 2)
        self.assertIn(("NABIL", "2026-11-19"), keys)
        self.assertIn(("HAL", "2026-11-20"), keys)

    def test_manifest_bound_resolutions_exclude_exact_exceptions(self):
        runtime, report, errors = convert(
            _ledger([
                _exc(),
                _exc(exception_id="e2", symbol="hal",
                     trade_date="2026-11-20"),
                _exc(exception_id="e3", disposition=RESOLVED_OK),
                _exc(exception_id="e4", disposition=RESOLVED_OK2),
            ]),
            resolutions={
                "e3": {"symbol": "NABIL", "trade_date": "2026-11-19",
                       "security_id": "2790", "decision_id": "dec-1"},
                "e4": {"symbol": "NABIL", "trade_date": "2026-11-19",
                       "security_id": "2790", "decision_id": "dec-1"},
            })
        self.assertEqual(errors, [])
        self.assertEqual(report["carried_count"], 2)
        self.assertEqual(report["excluded_authorized_resolved_count"], 2)
        self.assertEqual(report["claimed_resolved_held_count"], 0)
        self.assertEqual({r["symbol"] for r in runtime["exceptions"]},
                         {"NABIL", "HAL"})

    def test_mismatched_quarantine_key_does_not_release(self):
        # Grant binds a different trade_date -> record stays quarantined.
        runtime, report, errors = convert(
            _ledger([_exc(disposition=RESOLVED_OK)]),
            resolutions={"invalid_ohlc:r:s:1": {
                "symbol": "NABIL", "trade_date": "2026-11-20",
                "security_id": "2790", "decision_id": "dec-1"}})
        self.assertEqual(errors, [])
        self.assertEqual(report["carried_count"], 1)
        self.assertEqual(report["excluded_authorized_resolved_count"], 0)
        self.assertEqual(report["claimed_resolved_held_count"], 1)
        self.assertEqual(runtime["exceptions"][0]["disposition"],
                         "quarantined_unresolved")

    def test_PA04_resolved_prefix_no_longer_excludes_unknown_statuses(self):
        for bad in ("resolved_bogus", "resolved", "RESOLVED_WITH_FOO",
                    "quarantined", "release_approved", ""):
            with self.subTest(disposition=bad):
                runtime, _, errors = convert(_ledger([_exc(disposition=bad)]))
                self.assertIsNone(runtime)
                self.assertTrue(any("disposition" in e for e in errors))

    def test_wrong_input_schema_fails(self):
        runtime, _, errors = convert(_ledger([], schema_version="1.0"))
        self.assertIsNone(runtime)
        self.assertTrue(errors)

    def test_count_drift_fails(self):
        ledger = _ledger([_exc()])
        ledger["counts"]["total_exception_records"] = 5
        runtime, _, errors = convert(ledger)
        self.assertIsNone(runtime)
        self.assertTrue(any("count" in e for e in errors))

    def test_extra_repository_fails(self):
        ledger = _ledger([_exc()])
        ledger["source_audit"]["repositories"]["evil/repo"] = {
            "commit_sha": "d" * 40}
        runtime, _, errors = convert(ledger)
        self.assertIsNone(runtime)
        self.assertTrue(any("repositories" in e for e in errors))

    def test_bad_exception_rows_fail(self):
        for bad in (
                _exc(exception_id=""),
                _exc(trade_date="2026/11/19"),
                _exc(disposition=""),
        ):
            runtime, _, errors = convert(_ledger([bad]))
            self.assertIsNone(runtime, bad)
            self.assertTrue(errors)

    def test_duplicate_exception_ids_fail(self):
        runtime, _, errors = convert(_ledger([_exc(), _exc()]))
        self.assertIsNone(runtime)
        self.assertTrue(any("duplicate" in e for e in errors))


class ResolutionManifestTests(unittest.TestCase):
    def _write_manifest(self, tmp: Path, doc) -> tuple[Path, str]:
        path = tmp / "resolutions.json"
        raw = json.dumps(doc).encode()
        path.write_bytes(raw)
        return path, hashlib.sha256(raw).hexdigest()

    def test_valid_manifest_accepts_bound_resolution(self):
        from build_runtime_quarantine_ledger import load_resolutions
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            path, sha = self._write_manifest(
                tmp, _resolution_manifest([_sign_resolution(
                    _resolution("e3"))]))
            authorized, report, errors = load_resolutions(
                path, sha, approval_registry=_approval_registry(tmp),
                approval_key=_TEST_KEY)
            self.assertEqual(errors, [])
            self.assertEqual(report["accepted"], 1)
            self.assertIn("e3", authorized)
            self.assertEqual(authorized["e3"]["symbol"], "NABIL")

    def test_sha_mismatch_rejects_manifest(self):
        from build_runtime_quarantine_ledger import load_resolutions
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            path, _ = self._write_manifest(
                tmp, _resolution_manifest([_resolution("e3")]))
            authorized, _, errors = load_resolutions(path, "0" * 64)
            self.assertIsNone(authorized)
            self.assertTrue(errors)

    def test_unauthorized_resolution_fields_rejected(self):
        from build_runtime_quarantine_ledger import load_resolutions
        cases = [
            _resolution("e3", authorization="REJECTED"),
            _resolution("e3", independent_review=False),
            _resolution("e3", resolution="HOLD"),
            _resolution("e3", permitted_use="research_only"),
            _resolution("e3", policy_version="p149.old"),
            _resolution("e3", revoked_at="2026-11-29T00:00:00+00:00"),
            _resolution("e3", superseded_by="dec-9"),
            _resolution("e3", supporting_evidence_ids=[]),
        ]
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            registry = _approval_registry(tmp)
            for entry in cases:
                with self.subTest(entry=entry):
                    try:
                        _sign_resolution(entry)
                    except AssertionError:
                        pass
                    path, sha = self._write_manifest(
                        tmp, _resolution_manifest([entry]))
                    authorized, report, errors = load_resolutions(
                        path, sha, approval_registry=registry,
                        approval_key=_TEST_KEY)
                    self.assertIsNone(authorized)
                    self.assertEqual(report["accepted"], 0)
                    self.assertTrue(errors)

    def test_empty_manifest_reports_no_authorized_resolutions(self):
        from build_runtime_quarantine_ledger import load_resolutions
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            path, sha = self._write_manifest(
                tmp, _resolution_manifest([]))
            authorized, report, errors = load_resolutions(path, sha)
            self.assertEqual(errors, [])
            self.assertEqual(authorized, {})
            self.assertEqual(report["resolution_entries"], 0)


class MainTests(unittest.TestCase):
    def _write_input(self, td: Path, ledger) -> tuple[Path, str]:
        src = td / "in.json"
        src.write_text(json.dumps(ledger))
        return src, _sha(src)

    def test_main_writes_output_and_pin_digest(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src, sha = self._write_input(tmp, _ledger([_exc()]))
            out = tmp / "out.json"
            self.assertEqual(main(["--input", str(src),
                                   "--expected-sha256", sha,
                                   "--output", str(out)]), 0)
            payload = json.loads(out.read_text())
            self.assertEqual(payload["schema_version"], "1.0")
            self.assertEqual(len(payload["exceptions"]), 1)

    def test_PA05_sha_mismatch_rejected_and_output_preserved(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src, _ = self._write_input(tmp, _ledger([_exc()]))
            out = tmp / "out.json"
            out.write_text('{"previous": "valid"}')
            self.assertEqual(main(["--input", str(src),
                                   "--expected-sha256", "0" * 64,
                                   "--output", str(out)]), 2)
            # PA-06: previous artifact untouched on failure.
            self.assertEqual(out.read_text(), '{"previous": "valid"}')

    def test_main_refuses_invalid_input(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src, sha = self._write_input(tmp, _ledger([], schema_version="9.9"))
            out = tmp / "out.json"
            self.assertEqual(main(["--input", str(src),
                                   "--expected-sha256", sha,
                                   "--output", str(out)]), 1)
            self.assertFalse(out.exists())

    def test_input_parsed_from_verified_bytes_single_read(self):
        """TOCTOU regression: the ledger JSON is read once; the
        digest-verified bytes are the bytes parsed."""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src, sha = self._write_input(tmp, _ledger([_exc()]))
            reads = []
            real_read = Path.read_bytes

            def counting_read(self, *a, **kw):
                if self == src:
                    reads.append(1)
                return real_read(self, *a, **kw)

            with mock.patch.object(Path, "read_bytes", counting_read):
                self.assertEqual(main(["--input", str(src),
                                       "--expected-sha256", sha,
                                       "--output", str(tmp / "out.json")]), 0)
            self.assertEqual(len(reads), 1)

    def test_main_requires_expected_sha256_format(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src, _ = self._write_input(tmp, _ledger([_exc()]))
            out = tmp / "out.json"
            self.assertEqual(main(["--input", str(src),
                                   "--expected-sha256", "xyz",
                                   "--output", str(out)]), 2)


if __name__ == "__main__":
    unittest.main()

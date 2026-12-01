import json
import tempfile
import unittest
from pathlib import Path

from build_runtime_quarantine_ledger import convert, main
from app import quarantine_guard

REPOS = {
    "jaljala044/nepse-smc-data": {"commit_sha": "a" * 40},
    "jaljala044/nepse-history-starter": {"commit_sha": "b" * 40},
}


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


class ConvertTests(unittest.TestCase):
    def test_happy_path_produces_runtime_valid_ledger(self):
        runtime, report, errors = convert(_ledger([
            _exc(),
            _exc(exception_id="e2", symbol="hal", trade_date="2026-11-20"),
            _exc(exception_id="e3", disposition="resolved_with_nepse_field_evidence"),
        ]))
        self.assertEqual(errors, [])
        self.assertEqual(report["carried_count"], 2)
        self.assertEqual(report["excluded_resolved_count"], 1)
        self.assertEqual(runtime["schema_version"], "1.0")
        self.assertEqual(runtime["counts"]["total_exception_records"], 2)
        self.assertEqual({r["symbol"] for r in runtime["exceptions"]},
                         {"NABIL", "HAL"})
        # The emitted ledger must pass the real runtime validator.
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "q.json"
            import hashlib
            payload = json.dumps(runtime, indent=2, sort_keys=True) + "\n"
            path.write_text(payload)
            keys = quarantine_guard.quarantine_keys(
                path, hashlib.sha256(payload.encode()).hexdigest())
        self.assertIn(("NABIL", "2026-11-19"), keys)
        self.assertIn(("HAL", "2026-11-20"), keys)
        self.assertEqual(len(keys), 2)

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
                _exc(disposition="unknown_state"),
        ):
            runtime, _, errors = convert(_ledger([bad]))
            self.assertIsNone(runtime, bad)
            self.assertTrue(errors)

    def test_duplicate_exception_ids_fail(self):
        runtime, _, errors = convert(_ledger([_exc(), _exc()]))
        self.assertIsNone(runtime)
        self.assertTrue(any("duplicate" in e for e in errors))


class MainTests(unittest.TestCase):
    def test_main_writes_output_and_pin_digest(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "in.json"
            out = Path(td) / "out.json"
            src.write_text(json.dumps(_ledger([_exc()])))
            self.assertEqual(main(["--input", str(src), "--output", str(out)]), 0)
            payload = json.loads(out.read_text())
            self.assertEqual(payload["schema_version"], "1.0")
            self.assertEqual(len(payload["exceptions"]), 1)

    def test_main_refuses_invalid_input(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "in.json"
            out = Path(td) / "out.json"
            src.write_text(json.dumps(_ledger([], schema_version="9.9")))
            self.assertEqual(main(["--input", str(src), "--output", str(out)]), 1)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()

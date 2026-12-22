"""Agent 1 L5 semantic contract tests for the release-status read model.

A fake DuckDB connection supplies a deterministic two-generation ledger.
No real staging database is opened and no owner data is used.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import release_status


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class _FakeDuckDB:
    def __init__(self):
        self.active_manifest = json.dumps({
            "views": {
                "canonical_record_certification_v1": {
                    "table": "cert_ledger",
                    "columns": {"eligible": "BOOLEAN", "trade_date": "DATE"},
                    "digest": {"count": 4},
                },
                "held_records_v1": {
                    "table": "held_records_v1",
                    "columns": {},
                    "digest": {"count": 636},
                },
                "duplicate_groups_v1": {
                    "table": "duplicate_groups_v1",
                    "columns": {},
                    "digest": {"count": 9},
                },
            }
        })
        self.views = [
            ("canonical_record_certification_v1",),
            ("held_records_v1",),
            ("duplicate_groups_v1",),
        ]

    def connect(self, path, read_only=True):
        return _FakeConnection(self)


class _FakeConnection:
    def __init__(self, owner):
        self.owner = owner

    def close(self):
        pass

    def execute(self, sql, params=None):
        params = params or []
        if "SELECT active_bundle, previous_bundle" in sql:
            return _Rows([("bundle-active", "bundle-previous", "2026-12-05T10:00:00Z")])
        if "SELECT count(*) FROM staging_release_generations" in sql:
            return _Rows([(2,)])
        if "SELECT bundle_id, manifest_json FROM staging_release_generations" in sql:
            return _Rows([
                ("bundle-active", self.owner.active_manifest),
                ("bundle-previous", json.dumps({"views": {}})),
            ])
        if "SELECT manifest_json FROM staging_release_generations WHERE bundle_id=?" in sql:
            return _Rows([(self.owner.active_manifest,)])
        if "SELECT view_name FROM duckdb_views()" in sql:
            return _Rows(self.owner.views)
        if "information_schema.tables" in sql:
            name = params[0] if params else None
            return _Rows([(1 if name in {"cert_ledger", "held_records_v1", "duplicate_groups_v1"} else 0,)])
        if "SELECT count(*) FROM duckdb_views()" in sql:
            name = params[0] if params else None
            return _Rows([(1 if name in {v[0] for v in self.owner.views} else 0,)])
        if 'GROUP BY eligible' in sql and 'cert_ledger' in sql:
            return _Rows([("ELIGIBLE", 1), ("BLOCKED", 3)])
        if 'DESCRIBE "cert_ledger"' in sql:
            return _Rows([("eligible",), ("trade_date",), ("ca_clearance",), ("lifecycle",)])
        if 'SELECT max(trade_date) FROM "cert_ledger"' in sql:
            if "eligible='ELIGIBLE'" in sql or 'eligible = \'ELIGIBLE\'' in sql:
                return _Rows([("2026-12-04",)])
            return _Rows([("2026-12-07",)])  # newest ledger record is blocked
        if 'ca_clearance=' in sql:
            return _Rows([(2,)])
        if 'lifecycle<>' in sql:
            return _Rows([(4,)])
        if 'FROM "held_records_v1"' in sql:
            return _Rows([(636,)])
        if 'FROM "duplicate_groups_v1"' in sql:
            return _Rows([(9,)])
        return _Rows([])


class ReleaseStatusLevel5SemanticsTests(unittest.TestCase):
    def read_status(self):
        fake = _FakeDuckDB()
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "synthetic.duckdb"
            db_path.write_bytes(b"synthetic-test-file")
            with patch.dict(sys.modules, {"duckdb": fake}):
                return release_status._db_status(str(db_path))

    def test_certification_coverage_is_not_mislabeled_as_approved_records(self):
        result = self.read_status()
        label = result.get("certification_coverage", "")
        self.assertIn("ledger", label.lower())
        self.assertNotIn("certified rows", label.lower())
        self.assertEqual(result.get("certification", {}).get("ledger_rows"), 4)
        self.assertEqual(result.get("eligible_records"), 1)
        self.assertEqual(result.get("blocked_records"), 3)

    def test_latest_ledger_session_is_separate_from_latest_eligible_session(self):
        result = self.read_status()
        self.assertEqual(result.get("latest_certified_session"), "2026-12-07")
        self.assertEqual(result.get("latest_eligible_session"), "2026-12-04")
        self.assertEqual(result.get("eligible_records"), 1)

    def test_legacy_coverage_alias_cannot_imply_admission(self):
        result = self.read_status()
        self.assertEqual(result["latest_certified_session_semantics"],
                         "legacy_coverage_not_admission")
        self.assertEqual(result["latest_ledger_session"], "2026-12-07")
        self.assertEqual(result["latest_eligible_session"], "2026-12-04")
        self.assertEqual(result["latest_admitted_session"], release_status.UNKNOWN)
        self.assertEqual(result["admitted_records"], 0)

    def test_held_rows_and_duplicate_groups_expose_distinct_units(self):
        result = self.read_status()
        self.assertEqual(result.get("restricted_records"), 636)
        self.assertEqual(result.get("quarantined_records"), 9)
        self.assertEqual(result.get("restricted_records_unit"), "held_record_rows")
        self.assertEqual(result.get("quarantined_records_unit"), "duplicate_groups")

    def test_unknown_counts_are_not_normalized_to_zero(self):
        self.assertEqual(release_status.UNKNOWN, "UNKNOWN")
        self.assertIsNot(release_status.UNKNOWN, 0)
        self.assertEqual(release_status._count(_FakeConnection(_FakeDuckDB()), "missing-view"), "UNKNOWN")


if __name__ == "__main__":
    unittest.main()

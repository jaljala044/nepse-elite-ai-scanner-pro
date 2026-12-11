from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import duckdb

from app.restricted_candidate_ingestion import (
    EXPECTED_SOURCE_COLUMNS,
    admitted_candidates,
    candidate_id,
    import_restricted_candidates,
    integrity_report,
    load_handover,
    load_receipt,
    sha256_file,
)


def _row(index: int, **overrides):
    base = {column: None for column in EXPECTED_SOURCE_COLUMNS}
    base.update({
        "symbol": "NMB",
        "security_id": "238",
        "trade_date": f"2015-11-{index:02d}",
        "original_candidate_turnover": f"{1000000 + index}.0000",
        "candidate_volume": f"{100 + index}",
        "canonical_volume": f"{100 + index}",
        "reconstructed_volume": f"{100 + index}",
        "canonical_low": "470.0",
        "canonical_high": "488.0",
        "floorsheet_source_sha256": hashlib.sha256(str(index).encode()).hexdigest(),
        "consolidated_status": "MATHEMATICAL_PASS_ONLY",
        "ca_clearance": "UNVERIFIED",
        "admission_status": "NOT_ADMITTED",
    })
    base.update(overrides)
    return base


class RestrictedCandidateIngestionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.source = self.root / "source.duckdb"
        self.target = self.root / "staging" / "restricted.duckdb"
        self.rows = [
            _row(16),
            _row(18, symbol="NABIL", security_id="101"),
            _row(19, consolidated_status="MULTI_EVIDENCE_MATCH"),
        ]
        self.handover = self.root / "handover.json"
        self.write_source(self.rows)

    def tearDown(self):
        self.tmp.cleanup()

    def write_source(self, rows):
        if self.source.exists():
            self.source.unlink()
        con = duckdb.connect(str(self.source))
        try:
            con.execute(
                "CREATE TABLE restricted_candidates ("
                + ", ".join(f"{column} VARCHAR" for column in EXPECTED_SOURCE_COLUMNS)
                + ")"
            )
            placeholders = ",".join("?" for _ in EXPECTED_SOURCE_COLUMNS)
            con.executemany(
                f"INSERT INTO restricted_candidates VALUES ({placeholders})",
                [tuple(row[column] for column in EXPECTED_SOURCE_COLUMNS) for row in rows],
            )
        finally:
            con.close()
        self.handover.write_text(json.dumps({
            "assigned_agent": "Agent 9",
            "source_database": str(self.source),
            "source_sha256": sha256_file(self.source),
            "table": "restricted_candidates",
            "records": len(rows),
            "certified": 0,
            "admitted": 0,
            "production": "HOLD",
            "ai_buy": "DISABLED",
            "integration_mode": "RESTRICTED_STAGING_ONLY",
        }))

    def refresh_handover(self, records):
        manifest = json.loads(self.handover.read_text())
        manifest["source_sha256"] = sha256_file(self.source)
        manifest["records"] = records
        self.handover.write_text(json.dumps(manifest))

    def run_import(self, **kwargs):
        handover = load_handover(self.handover)
        options = dict(
            expected_source_database_sha256=handover["source_sha256"],
            expected_source_sha256=handover["source_sha256"],
            expected_rows=handover["records"],
        )
        options.update(kwargs)
        return import_restricted_candidates(self.source, self.target, **options)

    def test_import_is_restricted_and_never_admitted(self):
        report = self.run_import()
        self.assertEqual(report["status"], "IMPORTED_RESTRICTED_STAGING_ONLY")
        self.assertEqual(report["rows_inserted"], 3)
        self.assertEqual(report["rows_duplicate"], 0)
        self.assertEqual(report["certified"], 0)
        self.assertEqual(report["admitted"], 0)
        self.assertEqual(report["production"], "HOLD")
        self.assertEqual(report["ai_buy"], "DISABLED")
        self.assertEqual(report["source_database_sha256"], sha256_file(self.source))
        con = duckdb.connect(str(self.target), read_only=True)
        try:
            statuses = con.execute(
                "SELECT admission_status, certified, COUNT(*) FROM restricted_candidates "
                "GROUP BY 1, 2"
            ).fetchall()
        finally:
            con.close()
        self.assertEqual(statuses, [("NOT_ADMITTED", False, 3)])
        self.assertEqual(admitted_candidates(self.target), [])

    def test_integrity_report_is_ok(self):
        self.run_import()
        report = integrity_report(
            self.target,
            expected_source_database_sha256=sha256_file(self.source),
            expected_source_sha256=sha256_file(self.source),
            expected_rows=3,
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["rows_on_disk"], 3)
        self.assertEqual(report["distinct_candidate_ids"], 3)
        self.assertEqual(report["certified"], 0)
        self.assertEqual(report["admitted"], 0)
        self.assertTrue(report["checks"]["production_blocked"])

    def test_replay_is_idempotent(self):
        first = self.run_import()
        second = self.run_import()
        self.assertEqual(first["rows_inserted"], 3)
        self.assertEqual(second["rows_inserted"], 0)
        self.assertEqual(second["rows_duplicate"], 3)
        report = integrity_report(self.target)
        self.assertEqual(report["rows_on_disk"], 3)
        self.assertEqual(report["batch_count"], 2)

    def test_source_database_checksum_mismatch_rejected(self):
        with self.assertRaisesRegex(ValueError, "database SHA-256 mismatch"):
            self.run_import(expected_source_database_sha256="0" * 64)
        self.assertFalse(self.target.exists())

    def test_row_count_pin_mismatch_rejected(self):
        with self.assertRaisesRegex(ValueError, "row count"):
            self.run_import(expected_rows=99)
        self.assertFalse(self.target.exists())

    def test_invalid_source_lineage_digest_rejected(self):
        with self.assertRaisesRegex(ValueError, "source_sha256"):
            self.run_import(expected_source_sha256="not-a-digest")
        self.assertFalse(self.target.exists())

    def test_duplicate_source_records_rejected_before_write(self):
        self.write_source([_row(16), _row(16)])
        with self.assertRaisesRegex(ValueError, "not unique"):
            self.run_import()
        self.assertFalse(self.target.exists())

    def test_source_claiming_admission_is_rejected(self):
        self.write_source([_row(16, admission_status="ADMITTED")])
        with self.assertRaisesRegex(ValueError, "claims admission"):
            self.run_import()
        self.assertFalse(self.target.exists())

    def test_schema_mismatch_rejected(self):
        self.source.unlink()
        con = duckdb.connect(str(self.source))
        try:
            con.execute('CREATE TABLE restricted_candidates (symbol VARCHAR, trade_date VARCHAR)')
        finally:
            con.close()
        self.refresh_handover(1)
        with self.assertRaisesRegex(ValueError, "pinned restricted schema"):
            self.run_import()

    def test_rollback_leaves_no_batch_on_failed_insert(self):
        # Pre-create an incompatible target table so the insert fails mid-transaction.
        self.target.parent.mkdir(parents=True, exist_ok=True)
        con = duckdb.connect(str(self.target))
        try:
            con.execute("CREATE TABLE restricted_candidates (candidate_id VARCHAR PRIMARY KEY)")
            con.execute("""
                CREATE TABLE restricted_import_batches (batch_id VARCHAR PRIMARY KEY)
            """)
        finally:
            con.close()
        with self.assertRaises(Exception):
            self.run_import()
        con = duckdb.connect(str(self.target), read_only=True)
        try:
            self.assertEqual(
                con.execute("SELECT COUNT(*) FROM restricted_import_batches").fetchone()[0], 0
            )
            self.assertEqual(
                con.execute("SELECT COUNT(*) FROM restricted_candidates").fetchone()[0], 0
            )
        finally:
            con.close()

    def test_admitted_status_is_structurally_blocked(self):
        self.run_import()
        con = duckdb.connect(str(self.target))
        try:
            with self.assertRaises(Exception):
                con.execute(
                    "UPDATE restricted_candidates SET admission_status = 'ADMITTED'"
                )
            with self.assertRaises(Exception):
                con.execute("UPDATE restricted_candidates SET certified = TRUE")
            with self.assertRaises(Exception):
                con.execute(
                    "INSERT INTO restricted_candidates (candidate_id, symbol, trade_date, "
                    "source_admission_status, admission_status, certified, import_batch_id) "
                    "VALUES ('x', 'NMB', '2015-11-16', 'NOT_ADMITTED', 'ADMITTED', FALSE, 'b')"
                )
        finally:
            con.close()

    def test_candidate_id_is_deterministic_and_field_sensitive(self):
        first = _row(16)
        second = _row(16, canonical_high="999.0")
        self.assertEqual(candidate_id(first), candidate_id(dict(first)))
        self.assertNotEqual(candidate_id(first), candidate_id(second))
        self.assertEqual(len(candidate_id(first)), 64)

    def test_status_endpoint_exposes_counts_only(self):
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from app.main import app

        self.run_import()
        with patch.dict("os.environ", {"NEPSE_RESTRICTED_CANDIDATE_DB": str(self.target)}):
            with TestClient(app) as client:
                response = client.get("/v1/research/restricted-candidates/status")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["mode"], "restricted_staging_only")
        self.assertEqual(body["production"], "HOLD")
        self.assertEqual(body["ai_buy"], "DISABLED")
        self.assertFalse(body["production_eligible"])
        self.assertEqual(body["records_exposed"], 0)
        self.assertEqual(body["certified"], 0)
        self.assertEqual(body["admitted"], 0)
        self.assertEqual(body["rows_on_disk"], 3)
        self.assertTrue(body["ok"])
        self.assertNotIn("candidates", body)
        self.assertNotIn("trade_date", body)

    def test_receipt_must_match_handover(self):
        receipt_path = self.root / "receipt.json"
        handover = load_handover(self.handover)
        receipt = {
            "database": str(self.source),
            "database_sha256": handover["source_sha256"],
            "source_sha256": "a" * 64,
            "rows": 3,
            "distinct": 3,
            "certified": 0,
            "admitted": 0,
            "production": "HOLD",
            "ai_buy": "DISABLED",
        }
        receipt_path.write_text(json.dumps(receipt))
        self.assertEqual(load_receipt(receipt_path, handover)["source_sha256"], "a" * 64)
        for field, value, pattern in (
            ("database_sha256", "b" * 64, "database digest"),
            ("rows", 4, "row count"),
            ("distinct", 4, "distinct count"),
            ("certified", 1, "certified or admitted"),
            ("production", "LIVE", "production"),
            ("ai_buy", "ENABLED", "AI/BUY"),
        ):
            bad_path = self.root / "bad-receipt.json"
            bad_path.write_text(json.dumps(dict(receipt, **{field: value})))
            with self.assertRaisesRegex(ValueError, pattern):
                load_receipt(bad_path, handover)

    def test_handover_fails_closed(self):
        manifest = json.loads(self.handover.read_text())
        for field, value, pattern in (
            ("certified", 1, "certified or admitted"),
            ("admitted", 1, "certified or admitted"),
            ("production", "LIVE", "production"),
            ("ai_buy", "ENABLED", "AI/BUY"),
            ("integration_mode", "PRODUCTION", "restricted-staging-only"),
        ):
            bad = dict(manifest, **{field: value})
            bad_path = self.root / "bad.json"
            bad_path.write_text(json.dumps(bad))
            with self.assertRaisesRegex(ValueError, pattern):
                load_handover(bad_path)


if __name__ == "__main__":
    unittest.main()

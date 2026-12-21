from __future__ import annotations

import hashlib
import inspect
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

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


STATUS_PATH = "/v1/research/restricted-candidates/status"
STATUS_SECRET = "synthetic-test-proxy-secret-at-least-32-bytes"
STATUS_ENV = {"NEPSE_PROXY_SECRET": STATUS_SECRET, "NEPSE_ADMIN_SUBJECTS": "status-admin"}
STATUS_HEADERS = {"x-nepse-proxy-secret": STATUS_SECRET, "x-nepse-subject": "status-admin"}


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

    def test_nonfinite_nonpositive_and_fractional_numeric_fields_are_rejected(self):
        cases = (
            ("owner_turnover", "NaN", "invalid finite positive decimal"),
            ("owner_turnover", "Infinity", "invalid finite positive decimal"),
            ("owner_turnover", "0", "invalid finite positive decimal"),
            ("owner_turnover", "-1", "invalid finite positive decimal"),
            ("reconstructed_volume", "NaN", "invalid finite positive decimal"),
            ("reconstructed_volume", "Infinity", "invalid finite positive decimal"),
            ("reconstructed_volume", "0", "invalid finite positive decimal"),
            ("reconstructed_volume", "-1", "invalid finite positive decimal"),
            ("reconstructed_volume", "1.5", "non-integral positive volume"),
        )
        for field, value, message in cases:
            with self.subTest(field=field, value=value):
                self.write_source([_row(16, **{field: value})])
                with self.assertRaisesRegex(ValueError, message):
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

    def test_status_endpoint_rejects_unauthorized_before_database_access(self):
        from fastapi.testclient import TestClient
        from app.main import app

        for mode in ("", "private"):
            with self.subTest(mode=mode), patch.dict("os.environ", {
                **STATUS_ENV, "NEPSE_DEPLOYMENT_MODE": mode,
            }), patch("app.main.restricted_integrity_report") as integrity:
                with TestClient(app) as client:
                    for headers, expected in (
                        ({}, 401),
                        ({"x-nepse-subject": "status-admin"}, 401),
                        ({**STATUS_HEADERS, "x-nepse-proxy-secret": "wrong"}, 401),
                        ({**STATUS_HEADERS, "x-nepse-subject": "ordinary-user"}, 403),
                    ):
                        response = client.get(STATUS_PATH, headers=headers)
                        self.assertEqual(response.status_code, expected)
                        self.assertIn("no-store", response.headers["cache-control"])
                    with patch.dict("os.environ", {"NEPSE_ADMIN_SUBJECTS": ""}):
                        response = client.get(STATUS_PATH, headers=STATUS_HEADERS)
                        self.assertEqual(response.status_code, 403)
                        self.assertIn("no-store", response.headers["cache-control"])
                integrity.assert_not_called()

    def test_status_endpoint_exposes_counts_only(self):
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from app.main import app

        self.run_import()
        with patch.dict("os.environ", {**STATUS_ENV, "NEPSE_RESTRICTED_CANDIDATE_DB": str(self.target)}):
            with TestClient(app) as client:
                response = client.get(STATUS_PATH, headers=STATUS_HEADERS)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["cache-control"])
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

    # --- Phase 2 adversarial coverage -------------------------------------

    def test_corrupted_source_database_bytes_rejected(self):
        self.run_import()  # establish a pinned target from the clean source
        # Corrupt the DuckDB header, not just the tail, so the file is
        # unreadable even if an operator re-pins to the tampered bytes.
        original = self.source.read_bytes()
        self.source.write_bytes(b"not-a-duckdb-file" + original[18:])
        stale_pin = self.handover.read_text()
        with self.assertRaisesRegex(ValueError, "database SHA-256 mismatch"):
            self.run_import()
        manifest = json.loads(stale_pin)
        manifest["source_sha256"] = sha256_file(self.source)
        self.handover.write_text(json.dumps(manifest))
        with self.assertRaises(Exception):
            self.run_import()

    def test_source_mutated_during_read_is_rejected(self):
        digest = sha256_file(self.source)
        with patch(
            "app.restricted_candidate_ingestion.sha256_file",
            side_effect=[digest, "0" * 64],
        ):
            with self.assertRaisesRegex(ValueError, "changed during ingestion"):
                self.run_import()
        self.assertFalse(self.target.exists())

    def test_corrupted_manifest_is_rejected(self):
        self.handover.write_text("{not json")
        with self.assertRaises(ValueError):
            load_handover(self.handover)

        valid = {
            "assigned_agent": "Agent 9",
            "source_database": str(self.source),
            "source_sha256": sha256_file(self.source),
            "table": "restricted_candidates",
            "records": 3,
            "certified": 0,
            "admitted": 0,
            "production": "HOLD",
            "ai_buy": "DISABLED",
            "integration_mode": "RESTRICTED_STAGING_ONLY",
        }
        for payload, pattern in (
            ("[]", "JSON object"),
            (json.dumps({k: v for k, v in valid.items() if k != "source_sha256"}), "missing keys"),
            (json.dumps(dict(valid, source_sha256="z" * 64)), "source_sha256"),
            (json.dumps(dict(valid, records=True)), "record count"),
        ):
            self.handover.write_text(payload)
            with self.subTest(payload=payload[:20]), self.assertRaisesRegex(ValueError, pattern):
                load_handover(self.handover)

    def test_corrupted_target_database_fails_closed(self):
        self.target.parent.mkdir(parents=True, exist_ok=True)
        self.target.write_bytes(b"this is not a duckdb database")
        with self.assertRaises(Exception):
            integrity_report(self.target)

        from fastapi.testclient import TestClient
        from app.main import app

        with patch.dict("os.environ", {**STATUS_ENV, "NEPSE_RESTRICTED_CANDIDATE_DB": str(self.target)}):
            with TestClient(app) as client:
                response = client.get(STATUS_PATH, headers=STATUS_HEADERS)
        self.assertEqual(response.status_code, 503)
        self.assertIn("no-store", response.headers["cache-control"])
        self.assertNotIn("candidate_id", response.text)

    def test_atomic_rollback_when_insert_fails_mid_batch(self):
        from app import restricted_candidate_ingestion as module

        real_insert = module._insert_rows

        def insert_then_fail(con, rows):
            real_insert(con, rows)
            raise RuntimeError("simulated interruption after partial write")

        with patch.object(module, "_insert_rows", side_effect=insert_then_fail):
            with self.assertRaisesRegex(RuntimeError, "simulated interruption"):
                self.run_import()

        report = integrity_report(self.target)
        self.assertEqual(report["rows_on_disk"], 0)
        self.assertEqual(report["batch_count"], 0)
        self.assertTrue(report["ok"])

    def test_concurrent_imports_are_serialized_and_idempotent(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.run_import(), range(2)))
        inserted = sorted(r["rows_inserted"] for r in results)
        duplicates = sorted(r["rows_duplicate"] for r in results)
        self.assertEqual(inserted, [0, 3])
        self.assertEqual(duplicates, [0, 3])
        self.assertEqual(sorted(
            (r["rows_inserted"], r["rows_duplicate"]) for r in results
        ), [(0, 3), (3, 0)])
        report = integrity_report(self.target)
        self.assertEqual(report["rows_on_disk"], 3)
        self.assertEqual(report["distinct_candidate_ids"], 3)
        self.assertEqual(report["batch_count"], 2)
        self.assertEqual(report["certified"], 0)
        self.assertEqual(report["admitted"], 0)
        self.assertTrue(report["ok"])

    def test_malformed_records_are_rejected(self):
        cases = (
            ({"trade_date": "20151116"}, "noncanonical trade date"),
            ({"trade_date": "2015-02-30"}, "noncanonical trade date"),
            ({"symbol": "   "}, "empty symbol"),
            ({"symbol": ""}, "empty symbol"),
            ({"admission_status": "CERTIFIED"}, "claims admission"),
            ({"admission_status": "admitted"}, "claims admission"),
        )
        for overrides, pattern in cases:
            with self.subTest(overrides=overrides):
                self.write_source([_row(16, **overrides)])
                with self.assertRaisesRegex(ValueError, pattern):
                    self.run_import()
                self.assertFalse(self.target.exists())

    def test_duplicate_import_from_copied_source_is_idempotent(self):
        first = self.run_import()
        self.assertEqual(first["rows_inserted"], 3)
        copy = self.root / "source-copy.duckdb"
        copy.write_bytes(self.source.read_bytes())
        self.assertTrue(copy.exists())
        handover = load_handover(self.handover)
        second = import_restricted_candidates(
            copy,
            self.target,
            expected_source_database_sha256=sha256_file(copy),
            expected_source_sha256=handover["source_sha256"],
            expected_rows=3,
        )
        self.assertEqual(second["rows_inserted"], 0)
        self.assertEqual(second["rows_duplicate"], 3)
        report = integrity_report(self.target)
        self.assertEqual(report["rows_on_disk"], 3)
        self.assertEqual(report["distinct_candidate_ids"], 3)

    def test_production_api_cannot_reference_candidate_rows(self):
        from app import main

        source = inspect.getsource(main)
        for forbidden in (
            "admitted_candidates",
            "import_restricted_candidates",
            "restricted_candidates",
            "load_handover",
        ):
            self.assertNotIn(forbidden, source)
        restricted_routes = [
            route.path for route in main.app.routes
            if "restricted" in getattr(route, "path", "")
        ]
        self.assertEqual(
            restricted_routes, ["/v1/research/restricted-candidates/status"]
        )

    def test_status_endpoint_exposes_no_candidate_values(self):
        from fastapi.testclient import TestClient
        from app.main import app

        self.run_import()
        with patch.dict("os.environ", {**STATUS_ENV, "NEPSE_RESTRICTED_CANDIDATE_DB": str(self.target)}):
            with TestClient(app) as client:
                body = client.get(STATUS_PATH, headers=STATUS_HEADERS).json()
        serialized = json.dumps(body)
        for candidate in self.rows:
            self.assertNotIn(candidate["floorsheet_source_sha256"], serialized)
            self.assertNotIn(str(candidate["original_candidate_turnover"]), serialized)
        self.assertEqual(set(body).isdisjoint(
            {"candidates", "rows", "records", "trade_date", "candidate_id"}), True)


if __name__ == "__main__":
    unittest.main()

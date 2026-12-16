import csv
import hashlib
import io
import unittest

from app.p4_38_public_export_intake import (
    parse_csv_bytes, parse_export_bytes, build_import_manifest, normalize_ohlcv_rows,
    normalize_close_only_rows, reconcile_provider_rows, normalize_floorsheet_rows,
    find_session_gaps, evaluate_first_trade_evidence, assess_identity_evidence,
    build_no_api_readiness,
)


class PublicExportIntakeTests(unittest.TestCase):
    def export(self, rows, provider="sharehub", symbol="BENH"):
        fields = list(dict.fromkeys(key for row in rows for key in row)) if rows else ["date", "close"]
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        raw = stream.getvalue().encode("utf-8")
        parsed = parse_csv_bytes(raw)
        manifest = build_import_manifest(
            provider=provider, symbol=symbol, filename=f"{provider}-{symbol}.csv",
            artifact_ref=f"test-artifacts/{provider}-{symbol}.csv", raw=raw,
            source_url=f"https://{provider}.example/export.csv",
            captured_at="2026-11-28T12:00:00+00:00",
        )
        return raw, parsed, manifest

    def test_csv_utf8_bom_and_rows(self):
        self.assertEqual(parse_csv_bytes(b"\xef\xbb\xbfdate,close\n2026-11-27,10\n")[0]["close"], "10")

    def test_empty_or_invalid_csv_rejected(self):
        with self.assertRaises(ValueError):
            parse_csv_bytes(b"")
        with self.assertRaisesRegex(ValueError, "malformed_csv"):
            parse_csv_bytes(b'"date,close\n2026-11-27,10\n')

    def test_csv_with_bracket_or_brace_prefixed_header_uses_same_parser_for_verification(self):
        for first_header in ("[source]", "{source}"):
            raw = (f"{first_header},date,open,high,low,close,volume\\n"
                   "manual,2026-11-27,99,101,98,100,1000\\n").encode()
            rows = parse_export_bytes(raw)
            manifest = build_import_manifest(provider="sharehub", symbol="BENH",
                filename="prefixed-header.csv", raw=raw, source_url=None,
                captured_at="2026-11-28T12:00:00+00:00")
            result = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
                rows=rows, manifest=manifest, raw_export=raw)
            self.assertEqual(len(result["records"]), 1)
            self.assertEqual(result["import_verification_status"], "VERIFIED")

    def test_empty_export_exposes_import_verification_outcome(self):
        raw = b"[]"
        manifest = build_import_manifest(provider="sharehub", symbol="BENH",
            filename="empty.json", raw=raw, source_url=None,
            captured_at="2026-11-28T12:00:00+00:00")
        verified = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
            rows=[], manifest=manifest, raw_export=raw)
        self.assertEqual(verified["records"], [])
        self.assertEqual(verified["rejected"], [])
        self.assertEqual(verified["import_verification_status"], "VERIFIED")
        self.assertEqual(verified["verified_input_rows"], 0)
        rejected = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
            rows=[], manifest=manifest, raw_export=None)
        self.assertEqual(rejected["records"], [])
        self.assertEqual(rejected["rejected"], [])
        self.assertEqual(rejected["import_verification_status"], "REJECTED")
        self.assertIn("import_manifest_raw_export_bytes_required",
                      rejected["import_verification_errors"])

    def test_floorsheet_rejects_unsupported_manifest_provider_before_lineage(self):
        result = normalize_floorsheet_rows(symbol="BENH", rows=[],
            manifest={"provider_id": []}, raw_export=b"[]")
        self.assertEqual(result["records"], [])
        self.assertEqual(result["import_verification_status"], "REJECTED")
        self.assertEqual(result["import_verification_errors"],
                         ["import_manifest_provider_unsupported"])

    def test_json_export_rows_supported(self):
        raw = b'[{"date":"2026-11-27","close":10}]'
        self.assertEqual(parse_export_bytes(raw), [{"date": "2026-11-27", "close": 10}])

    def test_manifest_hash_and_manual_mode(self):
        raw = b"date,close\n"
        m = build_import_manifest(provider="sharehub", symbol="BENH", filename="export.csv",
            raw=raw, source_url=None, captured_at="2026-11-28T12:00:00+04:00")
        self.assertEqual(m["raw_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(len(m["manifest_sha256"]), 64)
        self.assertEqual(m["artifact_ref"], "export.csv")
        self.assertFalse(m["subscription_bypass"])
        self.assertFalse(m["production_admission_allowed"])

    def test_naive_timestamp_rejected(self):
        with self.assertRaises(ValueError):
            build_import_manifest(provider="chukul", symbol="BENH", filename="x.csv",
                raw=b"x", source_url=None, captured_at="2026-11-28T12:00:00")

    def row(self, close=100):
        return {"date": "2026-11-27", "open": 99, "high": 101, "low": 98,
                "close": close, "volume": 1000}

    def test_ohlcv_normalization_and_duplicate_quarantine(self):
        raw, rows, manifest = self.export([self.row(), self.row()])
        result = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
            rows=rows, manifest=manifest, raw_export=raw)
        self.assertEqual(len(result["records"]), 0)
        self.assertEqual([item["reason"] for item in result["rejected"]],
                         ["duplicate_symbol_session", "duplicate_symbol_session"])

    def test_invalid_ohlc_rejected(self):
        raw, rows, manifest = self.export([{**self.row(), "high": 98}])
        result = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
            rows=rows, manifest=manifest, raw_export=raw)
        self.assertEqual(len(result["records"]), 0)
        self.assertEqual(result["rejected"][0]["raw_artifact_sha256"], manifest["raw_sha256"])

    def test_chukul_alias_precedence_and_provider_conflict(self):
        raw_a, rows_a, manifest_a = self.export([self.row(100)], "sharehub")
        raw_b, rows_b, manifest_b = self.export([{
            "trading_date": "2026-11-27", "openPrice": 99, "highPrice": 106,
            "lowPrice": 98, "closePrice": 105, "totalVolume": 1000,
        }], "chukul")
        a = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
            rows=rows_a, manifest=manifest_a, raw_export=raw_a)
        b = normalize_ohlcv_rows(provider="chukul", symbol="BENH",
            rows=rows_b, manifest=manifest_b, raw_export=raw_b)
        self.assertEqual(reconcile_provider_rows([a, b])[0]["status"], "CONFLICT_REVIEW")

    def test_missing_or_mismatched_manifest_rejects_rows(self):
        raw, rows, manifest = self.export([self.row()])
        missing = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
            rows=rows, raw_export=raw)
        wrong_manifest = build_import_manifest(provider="chukul", symbol="BENH",
            filename="wrong.csv", raw=raw, source_url=None,
            captured_at="2026-11-28T12:00:00+00:00")
        wrong = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
            rows=rows, manifest=wrong_manifest, raw_export=raw)
        self.assertEqual(missing["rejected"][0]["reason"], "import_manifest_required")
        self.assertEqual(wrong["rejected"][0]["reason"], "import_manifest_provider_or_symbol_mismatch")

    def test_rows_must_be_derived_from_manifest_bound_bytes(self):
        raw, rows, manifest = self.export([self.row(10)])
        forged = [dict(rows[0], close="999")]
        result = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
            rows=forged, manifest=manifest, raw_export=raw)
        self.assertEqual(result["records"], [])
        self.assertEqual(result["rejected"][0]["reason"], "rows_do_not_match_manifest_bound_export")
        self.assertNotIn("raw_artifact_sha256", result["rejected"][0])

    def test_raw_export_digest_and_byte_count_are_verified(self):
        raw, rows, manifest = self.export([self.row()])
        changed = raw.replace(b",100,", b",999,")
        result = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
            rows=rows, manifest=manifest, raw_export=changed)
        self.assertEqual(result["records"], [])
        self.assertEqual(result["rejected"][0]["reason"], "import_manifest_raw_export_sha256_mismatch")

    def test_missing_raw_export_bytes_rejects_rows(self):
        raw, rows, manifest = self.export([self.row()])
        result = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
            rows=rows, manifest=manifest)
        self.assertEqual(result["records"], [])
        self.assertEqual(result["rejected"][0]["reason"], "import_manifest_raw_export_bytes_required")

    def test_single_provider_not_mislabeled_as_match(self):
        raw, rows, manifest = self.export([self.row()])
        result = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
            rows=rows, manifest=manifest, raw_export=raw)
        self.assertEqual(reconcile_provider_rows([result])[0]["status"], "SINGLE_PROVIDER")

    def test_close_only_never_ohlcv(self):
        raw, rows, manifest = self.export([{"date": "2026-11-27", "close": 10}], "public")
        result = normalize_close_only_rows(provider="public", symbol="BENH",
            rows=rows, manifest=manifest, raw_export=raw)
        self.assertFalse(result["ohlcv_eligible"])
        self.assertEqual(result["field_scope"], "daily_close_only")

    def test_floorsheet_aggregation_and_broker_semantics(self):
        raw, rows, manifest = self.export([
            {"date": "2026-11-27", "symbol": "BENH", "qty": 10, "rate": 100, "buyer_broker_no": 1},
            {"date": "2026-11-27", "symbol": "BENH", "qty": 5, "rate": 110, "seller_broker_no": 2},
        ])
        result = normalize_floorsheet_rows(symbol="BENH", rows=rows,
            manifest=manifest, raw_export=raw)
        self.assertEqual(result["records"][0]["trade_count"], 2)
        self.assertEqual(result["records"][0]["provider_id"], "sharehub")
        self.assertEqual(result["provider_id"], "sharehub")
        self.assertTrue(result["broker_numbers_are_execution_channels_not_owners"])
        self.assertFalse(result["coverage_verified"])

    def test_floorsheet_rejects_non_object_manifest_without_exception(self):
        raw, rows, _ = self.export([{"date": "2026-11-27", "symbol": "BENH", "qty": 1, "rate": 1}])
        result = normalize_floorsheet_rows(symbol="BENH", rows=rows, manifest=["bad"], raw_export=raw)
        self.assertEqual(result["records"], [])
        self.assertEqual(result["rejected"][0]["reason"], "import_manifest_required")

    def test_foreign_symbol_ignored(self):
        raw, rows, manifest = self.export([
            {"date": "2026-11-27", "symbol": "NABIL", "qty": 1, "rate": 1}
        ])
        result = normalize_floorsheet_rows(symbol="BENH", rows=rows,
            manifest=manifest, raw_export=raw)
        self.assertEqual(result["records"], [])

    def test_session_gap_detection(self):
        self.assertEqual(find_session_gaps(expected_sessions=["2026-11-26", "2026-11-27"],
            observed_sessions=["2026-11-26"]), ["2026-11-27"])

    def test_first_trade_requires_primary_and_complete_archive(self):
        good = evaluate_first_trade_evidence(listing_date="2026-10-13", scheduled_trade_date="2026-10-14",
            first_observed_trade_date="2026-10-14", archive_complete_from="2026-10-14",
            archive_complete_through="2026-11-27", primary_exchange_evidence=True)
        self.assertTrue(good["first_trade_date_verified"])
        bad = evaluate_first_trade_evidence(listing_date="2026-10-13", scheduled_trade_date="2026-10-14",
            first_observed_trade_date="2026-10-15", archive_complete_from="2026-10-14",
            archive_complete_through="2026-11-27", primary_exchange_evidence=True)
        self.assertFalse(bad["first_trade_date_verified"])

    def test_identity_remains_unapproved(self):
        result = assess_identity_evidence(symbol="BPW", security_id="id1",
            effective_from="2024-01-01", effective_to=None, evidence_refs=["notice"],
            primary_evidence=True)
        self.assertEqual(result["status"], "PRIMARY_EVIDENCE_REVIEW")
        self.assertFalse(result["production_identity_approved"])

    def test_no_api_is_supported(self):
        self.assertFalse(build_no_api_readiness()["api_required"])


if __name__ == "__main__":
    unittest.main()

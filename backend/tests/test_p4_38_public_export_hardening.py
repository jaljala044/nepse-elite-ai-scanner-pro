import csv
import io
import json
import unittest

from app.p4_38_public_export_intake import (
    build_import_manifest, normalize_ohlcv_rows, normalize_close_only_rows,
    normalize_floorsheet_rows, parse_csv_bytes, parse_export_bytes,
)


class PublicExportHardeningTests(unittest.TestCase):
    def export(self, rows, provider="sharehub", symbol="BENH"):
        fields = list(dict.fromkeys(key for row in rows for key in row)) if rows else ["date", "close"]
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        raw = stream.getvalue().encode("utf-8")
        parsed = parse_csv_bytes(raw)
        manifest = build_import_manifest(provider=provider, symbol=symbol,
            filename=f"{provider}-{symbol}.csv", artifact_ref=f"test-artifacts/{provider}-{symbol}.csv",
            raw=raw, source_url=f"https://{provider}.example/export.csv",
            captured_at="2026-11-28T12:00:00+00:00")
        return raw, parsed, manifest

    def test_ltp_is_not_an_ohlcv_close_fallback(self):
        raw, rows, manifest = self.export([{
            "date": "2026-11-27", "open": 99, "high": 101, "low": 98, "ltp": 100, "volume": 1000,
        }])
        result = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
            rows=rows, manifest=manifest, raw_export=raw)
        self.assertEqual(result["records"], [])
        self.assertIn("missing_ohlcv_field", result["rejected"][0]["reason"])

    def test_non_finite_ohlcv_is_rejected(self):
        for value in ("nan", "inf", "-inf"):
            raw, rows, manifest = self.export([{
                "date": "2026-11-27", "open": 99, "high": 101, "low": 98, "close": value, "volume": 1000,
            }])
            result = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
                rows=rows, manifest=manifest, raw_export=raw)
            self.assertEqual(result["records"], [])
            self.assertEqual(result["rejected"][0]["reason"], "non_finite_ohlcv_value")

    def test_malformed_date_suffix_is_rejected(self):
        raw, rows, manifest = self.export([{
            "date": "2026-11-27garbage", "open": 99, "high": 101, "low": 98, "close": 100, "volume": 1000,
        }])
        result = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
            rows=rows, manifest=manifest, raw_export=raw)
        self.assertEqual(result["records"], [])

    def test_non_finite_close_only_is_rejected(self):
        raw, rows, manifest = self.export([{"date": "2026-11-27", "close": "nan"}], "public")
        result = normalize_close_only_rows(provider="public", symbol="BENH",
            rows=rows, manifest=manifest, raw_export=raw)
        self.assertEqual(result["records"], [])

    def test_non_finite_floorsheet_values_are_rejected(self):
        raw, rows, manifest = self.export([{
            "date": "2026-11-27", "symbol": "BENH", "qty": "inf", "rate": 100,
        }])
        result = normalize_floorsheet_rows(symbol="BENH", rows=rows,
            manifest=manifest, raw_export=raw)
        self.assertEqual(result["records"], [])
        self.assertEqual(result["rejected"][0]["reason"], "non_finite_quantity_or_price")
        self.assertEqual(result["rejected"][0]["provider_id"], "sharehub")

    def test_manifest_tampering_is_rejected(self):
        raw, rows, manifest = self.export([{
            "date": "2026-11-27", "open": 99, "high": 101, "low": 98, "close": 100, "volume": 1000,
        }])
        manifest["artifact_ref"] = "tampered.csv"
        result = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
            rows=rows, manifest=manifest, raw_export=raw)
        self.assertEqual(result["records"], [])
        self.assertEqual(result["rejected"][0]["reason"], "import_manifest_sha256_mismatch")

    def test_accepted_and_rejected_rows_retain_manifest_lineage(self):
        raw, rows, manifest = self.export([
            {"date": "2026-11-27", "open": 99, "high": 101, "low": 98, "close": 100, "volume": 1000},
            {"date": "2026-11-28", "open": 99, "high": 98, "low": 97, "close": 100, "volume": 1000},
        ])
        result = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
            rows=rows, manifest=manifest, raw_export=raw)
        self.assertEqual(result["records"][0]["import_manifest_sha256"], manifest["manifest_sha256"])
        self.assertEqual(result["records"][0]["artifact_ref"], manifest["artifact_ref"])
        self.assertEqual(result["rejected"][0]["raw_artifact_sha256"], manifest["raw_sha256"])
        self.assertEqual(result["rejected"][0]["provider_id"], "sharehub")
        self.assertEqual(result["rejected"][0]["raw_row"], rows[1])
        self.assertEqual(result["records"][0]["provider_id"], "sharehub")

    def test_overflowing_json_integers_are_quarantined_per_row(self):
        huge = 10 ** 4000
        ohlcv_rows = [
            {"date": "2026-11-27", "open": 99, "high": 101, "low": 98, "close": 100, "volume": 1000},
            {"date": "2026-11-28", "open": 99, "high": huge, "low": 98, "close": 100, "volume": 1000},
        ]
        raw = json.dumps(ohlcv_rows).encode()
        parsed = parse_export_bytes(raw)
        manifest = build_import_manifest(provider="sharehub", symbol="BENH",
            filename="overflow-ohlcv.json", raw=raw, source_url=None,
            captured_at="2026-11-28T12:00:00+00:00")
        result = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
            rows=parsed, manifest=manifest, raw_export=raw)
        self.assertEqual(len(result["records"]), 1)
        self.assertEqual(len(result["rejected"]), 1)
        self.assertEqual(result["import_verification_status"], "VERIFIED")

        close_rows = [
            {"date": "2026-11-27", "close": 100},
            {"date": "2026-11-28", "close": huge},
        ]
        close_raw = json.dumps(close_rows).encode()
        close_parsed = parse_export_bytes(close_raw)
        close_manifest = build_import_manifest(provider="public", symbol="BENH",
            filename="overflow-close.json", raw=close_raw, source_url=None,
            captured_at="2026-11-28T12:00:00+00:00")
        close_result = normalize_close_only_rows(provider="public", symbol="BENH",
            rows=close_parsed, manifest=close_manifest, raw_export=close_raw)
        self.assertEqual(len(close_result["records"]), 1)
        self.assertEqual(len(close_result["rejected"]), 1)

        floor_rows = [
            {"date": "2026-11-27", "symbol": "BENH", "qty": 10, "rate": 100},
            {"date": "2026-11-28", "symbol": "BENH", "qty": huge, "rate": 100},
        ]
        floor_raw = json.dumps(floor_rows).encode()
        floor_parsed = parse_export_bytes(floor_raw)
        floor_manifest = build_import_manifest(provider="sharehub", symbol="BENH",
            filename="overflow-floorsheet.json", raw=floor_raw, source_url=None,
            captured_at="2026-11-28T12:00:00+00:00")
        floor_result = normalize_floorsheet_rows(symbol="BENH", rows=floor_parsed,
            manifest=floor_manifest, raw_export=floor_raw)
        self.assertEqual(len(floor_result["records"]), 1)
        self.assertEqual(len(floor_result["rejected"]), 1)

    def test_extra_csv_field_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_csv_bytes(b"date,close\n2026-11-27,10,extra\n")

    def test_unterminated_csv_header_is_converted_to_value_error(self):
        with self.assertRaisesRegex(ValueError, "malformed_csv"):
            parse_csv_bytes(b'"date,close\n2026-11-27,10\n')

    def test_duplicate_session_quarantines_both_rows_and_removes_candidate(self):
        raw, rows, manifest = self.export([
            {"date": "2026-11-27", "open": 99, "high": 101, "low": 98, "close": 100, "volume": 1000},
            {"date": "2026-11-27", "open": 99, "high": 102, "low": 98, "close": 101, "volume": 1100},
        ])
        result = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
            rows=rows, manifest=manifest, raw_export=raw)
        self.assertEqual(result["records"], [])
        self.assertEqual(
            [(item["row_index"], item["reason"]) for item in result["rejected"]],
            [(0, "duplicate_symbol_session"), (1, "duplicate_symbol_session")],
        )

    def test_duplicate_after_invalid_first_row_preserves_immutable_raw_row(self):
        raw, rows, manifest = self.export([
            {"date": "2026-11-27", "open": 99, "high": 98, "low": 97, "close": 98, "volume": 100},
            {"date": "2026-11-27", "open": 99, "high": 101, "low": 98, "close": 100, "volume": 1000},
        ])
        result = normalize_ohlcv_rows(provider="sharehub", symbol="BENH",
            rows=rows, manifest=manifest, raw_export=raw)
        self.assertEqual(result["records"], [])
        self.assertEqual([item["reason"] for item in result["rejected"]],
                         ["duplicate_symbol_session", "duplicate_symbol_session"])
        original_snapshot = dict(result["rejected"][0]["raw_row"])
        rows[0]["high"] = "999"
        self.assertEqual(result["rejected"][0]["raw_row"], original_snapshot)
        self.assertEqual(result["rejected"][1]["raw_row"], {
            "date": "2026-11-27", "open": "99", "high": "101", "low": "98",
            "close": "100", "volume": "1000",
        })
        self.assertEqual(result["rejected"][0]["prior_reason"], "invalid_ohlc_relationship")


if __name__ == "__main__":
    unittest.main()

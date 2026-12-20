import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from build_ohlcv_third_party_correction_overlay import build_overlay, write_overlay


REPO = "jaljala044/nepse-smc-data"
SOURCE_COMMIT = "ef9e217cd143f840ab22521b51293284d8e7a063"
EXTERNAL_COMMIT = "ffcc5c12f25a8344ec4e08fe1ff699301ead7c69"


def fixture(raw, external, *, external_status="matched_symbol", source_row=None,
            classification="partial_or_conflicting"):
    source = source_row or {
        "open": raw["Open"], "high": raw["High"], "low": raw["Low"],
        "close": raw["Close"], "volume": raw["Volume"],
    }
    ledger = {
        "source_audit": {"repositories": {REPO: {"commit_sha": SOURCE_COMMIT}}},
        "exceptions": [{
            "exception_id": "invalid_ohlc:sample",
            "exception_type": "invalid_ohlc",
            "symbol": "AHPC",
            "trade_date": "2009-11-25",
            "source_repository": REPO,
            "source_commit_sha": SOURCE_COMMIT,
            "source_path": "03_stock_charts_ohlcv/AHPC_OHLCV.csv",
            "source_file_sha256": "a" * 64,
            "source_csv_line": 2,
            "raw_source_row": raw,
        }],
    }
    external_report = {
        "external_source": "socrateai-official/nepse-open-data",
        "external_commit_sha": EXTERNAL_COMMIT,
        "license": "MIT; retain copyright and permission notice",
        "records": [{
            "symbol": "AHPC",
            "date": "2009-11-25",
            "external_status": external_status,
            "source_rows": {REPO: source},
            "external_row": external,
            "external_file_sha256": "b" * 64,
            "classification": classification,
        }],
    }
    return ledger, external_report


class ThirdPartyCorrectionOverlayTests(unittest.TestCase):
    def test_valid_external_row_becomes_research_candidate_only(self):
        raw = {"Date": "2009-11-25", "Open": "408.0", "High": "790.0",
               "Low": "790.0", "Close": "790.0", "Volume": "10.0"}
        external = {"open": "790.0", "high": "790.0", "low": "790.0",
                    "close": "790.0", "volume": "10"}
        ledger, report = fixture(raw, external)
        result = build_overlay(ledger, report)
        self.assertEqual(result["counts"]["candidate_rows"], 1)
        self.assertEqual(result["counts"]["unresolved_rows"], 0)
        candidate = result["candidates"][0]
        self.assertEqual(candidate["changed_fields"], ["open"])
        self.assertEqual(candidate["candidate_evidence"]["values"]["open"], "790.0")
        self.assertFalse(candidate["canonical_promotion_allowed"])
        self.assertFalse(candidate["training_use_allowed"])
        self.assertFalse(candidate["production_use_allowed"])
        self.assertFalse(candidate["raw_source_rows_modified"])

    def test_external_row_with_invalid_geometry_stays_unresolved(self):
        raw = {"Date": "2009-11-25", "Open": "408", "High": "790",
               "Low": "790", "Close": "790", "Volume": "10"}
        ledger, report = fixture(raw, {
            "open": "408", "high": "790", "low": "790", "close": "790", "volume": "10"
        })
        result = build_overlay(ledger, report)
        self.assertEqual(result["counts"]["candidate_rows"], 0)
        self.assertEqual(result["unresolved"][0]["reason"], "external_candidate_fails_ohlcv_geometry")

    def test_crosscheck_source_row_must_match_pinned_ledger_row(self):
        raw = {"Date": "2009-11-25", "Open": "408", "High": "790",
               "Low": "790", "Close": "790", "Volume": "10"}
        ledger, report = fixture(raw, {
            "open": "790", "high": "790", "low": "790", "close": "790", "volume": "10"
        }, source_row={"open": "407", "high": "790", "low": "790", "close": "790", "volume": "10"})
        result = build_overlay(ledger, report)
        self.assertEqual(result["counts"]["candidate_rows"], 0)
        self.assertEqual(result["unresolved"][0]["reason"], "crosscheck_source_row_does_not_match_pinned_ledger_row")

    def test_missing_external_record_is_retained_as_unresolved(self):
        ledger, report = fixture(
            {"Date": "2009-11-25", "Open": "408", "High": "790", "Low": "790", "Close": "790", "Volume": "10"},
            {}, external_status="not_published", classification="external_file_not_published",
        )
        result = build_overlay(ledger, report)
        self.assertEqual(result["counts"]["candidate_rows"], 0)
        self.assertEqual(result["unresolved"][0]["reason"], "external_file_not_published")

    def test_fractional_volume_is_rejected(self):
        raw = {"Date": "2009-11-25", "Open": "408", "High": "790",
               "Low": "790", "Close": "790", "Volume": "10"}
        ledger, report = fixture(raw, {
            "open": "790", "high": "790", "low": "790", "close": "790", "volume": "10.5"
        })
        result = build_overlay(ledger, report)
        self.assertEqual(result["counts"]["candidate_rows"], 0)
        self.assertEqual(result["unresolved"][0]["reason"], "external_candidate_fails_ohlcv_geometry")

    def test_duplicate_external_symbol_date_is_ambiguous(self):
        raw = {"Date": "2009-11-25", "Open": "408", "High": "790",
               "Low": "790", "Close": "790", "Volume": "10"}
        ledger, report = fixture(raw, {
            "open": "790", "high": "790", "low": "790", "close": "790", "volume": "10"
        })
        report["records"].append(dict(report["records"][0]))
        result = build_overlay(ledger, report)
        self.assertEqual(result["counts"]["candidate_rows"], 0)
        self.assertEqual(
            result["unresolved"][0]["reason"],
            "external_crosscheck_duplicate_symbol_date_ambiguous",
        )
        self.assertEqual(result["counts"]["external_duplicate_symbol_dates"], 1)
        self.assertEqual(result["counts"]["external_duplicate_rows"], 2)
        self.assertEqual(
            result["unresolved"][0]["external_duplicate_row_count"], 2,
        )
        self.assertEqual(
            [row["external_row"]["close"] for row in
             result["unresolved"][0]["external_duplicate_rows"]],
            ["790", "790"],
        )

    def test_single_ambiguity_record_preserves_embedded_csv_rows(self):
        raw = {"Date": "2009-11-25", "Open": "408", "High": "790",
               "Low": "790", "Close": "790", "Volume": "10"}
        ledger, report = fixture(raw, None, external_status="duplicate_symbol_rows")
        rows = [{"close": "790"}, {"close": "791"}]
        report["records"][0]["duplicate_external_rows"] = rows
        result = build_overlay(ledger, report)
        self.assertEqual(result["counts"]["candidate_rows"], 0)
        self.assertEqual(result["counts"]["external_duplicate_symbol_dates"], 1)
        self.assertEqual(result["counts"]["external_duplicate_rows"], 2)
        self.assertEqual([r["external_row"] for r in
                          result["unresolved"][0]["external_duplicate_rows"]], rows)

    def test_missing_source_pins_stay_unresolved(self):
        raw = {"Date": "2009-11-25", "Open": "408", "High": "790",
               "Low": "790", "Close": "790", "Volume": "10"}
        ledger, report = fixture(raw, {
            "open": "790", "high": "790", "low": "790", "close": "790", "volume": "10"
        })
        ledger["exceptions"][0]["source_commit_sha"] = None
        ledger["exceptions"][0]["source_file_sha256"] = None
        result = build_overlay(ledger, report)
        self.assertEqual(result["counts"]["candidate_rows"], 0)
        self.assertEqual(
            result["unresolved"][0]["reason"],
            "source_commit_or_file_hash_pin_missing_or_invalid",
        )

    def test_json_is_not_published_when_csv_write_fails(self):
        raw = {"Date": "2009-11-25", "Open": "408", "High": "790",
               "Low": "790", "Close": "790", "Volume": "10"}
        ledger, report = fixture(raw, {
            "open": "790", "high": "790", "low": "790", "close": "790", "volume": "10"
        })
        with TemporaryDirectory() as directory:
            root = Path(directory)
            ledger_path = root / "ledger.json"
            external_path = root / "external.json"
            json_path = root / "overlay.json"
            csv_path = root / "csv-output-directory"
            ledger_path.write_text(json.dumps(ledger), encoding="utf-8")
            external_path.write_text(json.dumps(report), encoding="utf-8")
            csv_path.mkdir()
            json_path.write_text('{"old": true}', encoding="utf-8")
            with self.assertRaises(IsADirectoryError):
                write_overlay(ledger_path, external_path, json_path, csv_path)
            self.assertFalse(json_path.exists())

    def test_only_invalid_ohlc_records_enter_overlay(self):
        ledger, report = fixture(
            {"Date": "2009-11-25", "Open": "408", "High": "790", "Low": "790", "Close": "790", "Volume": "10"},
            {"open": "790", "high": "790", "low": "790", "close": "790", "volume": "10"},
        )
        ledger["exceptions"].append({
            "exception_id": "cross_source_ohlcv_conflict:AHPC:2009-11-25",
            "exception_type": "cross_source_ohlcv_conflict",
            "symbol": "AHPC", "trade_date": "2009-11-25",
        })
        result = build_overlay(ledger, report)
        self.assertEqual(result["counts"]["invalid_source_rows"], 1)
        self.assertEqual(result["counts"]["candidate_rows"], 1)


if __name__ == "__main__":
    unittest.main()

import copy
import unittest

from validate_ohlcv_recovery_overlay import (
    HISTORY_COMMIT,
    OWNER_APPROVED,
    SAROJRANA_COMMIT,
    SMC_COMMIT,
    SOCRATEAI_COMMIT,
    validate_overlay,
)


def fixture():
    candidate = {"open": "10", "high": "12", "low": "9", "close": "11", "volume": "100"}
    raw = {
        "repository": "jaljala044/nepse-smc-data",
        "commit_sha": SMC_COMMIT,
        "path": "03_stock_charts_ohlcv/AAA_OHLCV.csv",
        "file_sha256": "a" * 64,
        "csv_line": 2,
        "ohlcv": {"Date": "2026-01-02", "Open": "8", "High": "12", "Low": "9", "Close": "11", "Volume": "100"},
    }
    return {
        "owner_approval": {
            "policy": "secondary-date-missing candidates may be accepted into the research overlay when pinned provenance and OHLCV geometry pass",
            "authorization": "user instruction received 2026-12-19",
            "canonical_promotion_allowed": False,
            "training_use_allowed": False,
            "production_use_allowed": False,
        },
        "summary": {
            "invalid_rows": 3,
            "evidence_backed_candidate_rows": 2,
            "unresolved_rows": 0,
            "non_trading_session_exclusions": 1,
            "rows_by_disposition": {
                OWNER_APPROVED: 1,
                "floor_transaction_reconstructed": 1,
                "non_trading_session_excluded": 1,
            },
        },
        "rows": [
            {
                "symbol": "AAA", "trade_date": "2026-01-02",
                "disposition": OWNER_APPROVED,
                "raw_source": raw,
                "candidate_source": {
                    "repository": "socrateai-official/nepse-open-data",
                    "commit_sha": SOCRATEAI_COMMIT,
                    "path": "ohlc_unadjusted_stock/unadj_2026-01-02.csv",
                    "file_sha256": "b" * 64,
                    "values": candidate,
                },
                "secondary_source": {
                    "repository": "sarojrana/nepse-data",
                    "commit_sha": SAROJRANA_COMMIT,
                    "path": "data/AAA_2000-01-01_2021-12-31.csv",
                    "file_sha256": None,
                    "git_blob_sha1": None,
                    "values": {},
                    "selection_status": OWNER_APPROVED,
                },
                "research_candidate_ohlcv": candidate,
                "canonical_promotion_allowed": False,
                "training_use_allowed": False,
                "production_use_allowed": False,
            },
            {
                "symbol": "BBB", "trade_date": "2016-11-13",
                "disposition": "floor_transaction_reconstructed",
                "raw_source": {
                    **raw, "path": "03_stock_charts_ohlcv/BBB_OHLCV.csv", "csv_line": 3,
                    "ohlcv": {"Date": "2016-11-13", "Open": "303", "High": "302", "Low": "295", "Close": "301", "Volume": "10"},
                },
                "floorsheet_evidence": {
                    "symbol": "BBB", "date": "2016-11-13",
                    "reconstructed_from_floorsheets": {"open": "297", "high": "302", "low": "295", "close": "301", "volume": 10, "trades": 1},
                    "verification": {
                        "source_repository": "rajeevpaudel/nepse-history",
                        "source_commit_sha": HISTORY_COMMIT,
                        "source_git_blob_sha": "c" * 40,
                        "matched_trade_count": 1,
                        "duplicate_transaction_ids": 0,
                        "volume_sum": 10,
                    },
                },
                "canonical_promotion_allowed": False,
                "training_use_allowed": False,
                "production_use_allowed": False,
            },
            {
                "symbol": "CCC", "trade_date": "2016-09-03",
                "disposition": "non_trading_session_excluded",
                "raw_source": {
                    **raw, "path": "03_stock_charts_ohlcv/CCC_OHLCV.csv", "csv_line": 4,
                    "ohlcv": {"Date": "2016-09-03", "Open": "10", "High": "10", "Low": "10", "Close": "10", "Volume": "1"},
                },
                "non_trading_session_evidence": {
                    "symbol": "CCC", "date": "2016-09-03", "weekday": "Saturday",
                    "status": "no_trading_session_evidenced",
                    "canonical_action": "exclude_from_trading_sessions",
                    "history_source": {
                        "repository": "rajeevpaudel/nepse-history",
                        "commit_sha": HISTORY_COMMIT,
                        "floorsheet_git_blob_sha": "d" * 40,
                        "daily_ohlcv_git_blob_sha": "e" * 40,
                        "floorsheet_transaction_count": 0,
                        "daily_ohlcv_record_count": 0,
                    },
                },
                "canonical_promotion_allowed": False,
                "training_use_allowed": False,
                "production_use_allowed": False,
            },
        ],
    }


class RecoveryOverlayValidatorTests(unittest.TestCase):
    def test_validates_owner_approved_floor_and_non_trading_dispositions(self):
        result = validate_overlay(
            fixture(),
            expected_rows=3,
            expected_dispositions={
                OWNER_APPROVED: 1,
                "floor_transaction_reconstructed": 1,
                "non_trading_session_excluded": 1,
            },
        )
        self.assertEqual(result["rows_verified"], 3)
        self.assertEqual(result["owner_approved_secondary_date_missing_rows"], 1)
        self.assertEqual(result["floorsheet_reconstructed_rows"], 1)
        self.assertEqual(result["non_trading_session_exclusions"], 1)
        self.assertFalse(result["canonical_promotion_allowed"])

    def test_rejects_candidate_with_invalid_ohlc_geometry(self):
        report = fixture()
        report["rows"][0]["research_candidate_ohlcv"]["low"] = "11.5"
        report["rows"][0]["candidate_source"]["values"]["low"] = "11.5"
        with self.assertRaisesRegex(ValueError, "OHLCV geometry"):
            validate_overlay(report, expected_rows=3, expected_dispositions=report["summary"]["rows_by_disposition"])

    def test_rejects_missing_candidate_file_hash(self):
        report = fixture()
        report["rows"][0]["candidate_source"]["file_sha256"] = None
        with self.assertRaisesRegex(ValueError, "candidate source path or SHA-256"):
            validate_overlay(report, expected_rows=3, expected_dispositions=report["summary"]["rows_by_disposition"])

    def test_rejects_owner_approved_row_without_authorization(self):
        report = fixture()
        report["owner_approval"]["authorization"] = "not recorded"
        with self.assertRaisesRegex(ValueError, "owner authorization"):
            validate_overlay(report, expected_rows=3, expected_dispositions=report["summary"]["rows_by_disposition"])

    def test_rejects_any_canonical_or_training_promotion(self):
        report = fixture()
        report["rows"][0]["canonical_promotion_allowed"] = True
        with self.assertRaisesRegex(ValueError, "canonical_promotion_allowed"):
            validate_overlay(report, expected_rows=3, expected_dispositions=report["summary"]["rows_by_disposition"])

    def test_rejects_duplicate_raw_source_locator(self):
        report = fixture()
        report["rows"][1]["raw_source"] = copy.deepcopy(report["rows"][0]["raw_source"])
        with self.assertRaisesRegex(ValueError, "duplicate raw source row locator"):
            validate_overlay(report, expected_rows=3, expected_dispositions=report["summary"]["rows_by_disposition"])


if __name__ == "__main__":
    unittest.main()

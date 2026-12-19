import copy
import csv
from copy import deepcopy
import hashlib
import tempfile
import unittest
from pathlib import Path

from verify_ohlcv_historical_floorsheet_manifest import git_blob_sha, reconstruct_records, verify_manifest


COMMIT = "c87b9d774fdd3ee46c3e96af9b72c810347ef47"


class HistoricalFloorsheetManifestTests(unittest.TestCase):
    def test_git_blob_sha_uses_git_object_header(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "sample.csv"
            path.write_bytes(b"abc")
            expected = hashlib.sha1(b"blob 3\0abc").hexdigest()
            self.assertEqual(git_blob_sha(path), expected)

    def test_reconstruct_records_orders_transactions_and_sums_volume(self):
        rows = [
            {"transaction_no": "102", "rate": "12", "quantity": "7", "amount": "84"},
            {"transaction_no": "101", "rate": "10", "quantity": "5", "amount": "50"},
        ]
        self.assertEqual(
            reconstruct_records(rows),
            {
                "open": "10", "high": "12", "low": "10", "close": "12",
                "volume": 12, "trades": 2, "total_amount": "134",
                "first_transaction_no": "101", "last_transaction_no": "102",
            },
        )

    def test_duplicate_transaction_ids_are_rejected(self):
        row = {"transaction_no": "101", "rate": "10", "quantity": "5", "amount": "50"}
        with self.assertRaisesRegex(ValueError, "duplicate transaction IDs"):
            reconstruct_records([row, row])

    def test_manifest_verifies_transaction_and_empty_saturday_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            floor_path = root / "data/floorsheet/2016/2016-09-12.csv"
            floor_path.parent.mkdir(parents=True)
            floor_path.write_text(
                "date,transaction_no,symbol,buyer,seller,quantity,rate,amount\n"
                "2016-09-12,101,API,1,2,5,10,50\n"
                "2016-09-12,102,API,1,2,7,12,84\n",
                encoding="utf-8",
            )
            empty_floor = root / "data/floorsheet/2016/2016-09-03.csv"
            empty_floor.write_text("date,transaction_no,symbol,buyer,seller,quantity,rate,amount\n", encoding="utf-8")
            empty_daily = root / "data/ohlcv/2016/2016-09-03.csv"
            empty_daily.parent.mkdir(parents=True)
            empty_daily.write_text("date,symbol,open,high,low,close,volume,turnover,trades\n", encoding="utf-8")
            blob = git_blob_sha(floor_path)
            empty_floor_blob = git_blob_sha(empty_floor)
            empty_daily_blob = git_blob_sha(empty_daily)
            manifest = {
                "source_repositories": {"history": {"commit_sha": COMMIT}},
                "floorsheet_files": [{"date": "2016-09-12", "history": {"path": "data/floorsheet/2016/2016-09-12.csv", "git_blob_sha": blob}}],
                "records": [{
                    "symbol": "API", "date": "2016-09-12",
                    "reconstructed_from_floorsheets": {"open": "10", "high": "12", "low": "10", "close": "12", "volume": 12, "trades": 2},
                    "verification": {
                        "source_repository": "rajeevpaudel/nepse-history", "source_commit_sha": COMMIT,
                        "source_path": "data/floorsheet/2016/2016-09-12.csv", "source_git_blob_sha": blob,
                        "matched_trade_count": 2, "duplicate_transaction_ids": 0, "volume_sum": 12,
                        "total_amount": 134, "first_transaction_no": "101", "last_transaction_no": "102",
                    },
                }],
                "non_trading_sessions": [{
                    "symbol": "API", "date": "2016-09-03", "status": "no_trading_session_evidenced",
                    "canonical_action": "exclude_from_trading_sessions",
                    "history_source": {
                        "repository": "rajeevpaudel/nepse-history", "commit_sha": COMMIT,
                        "floorsheet_path": "data/floorsheet/2016/2016-09-03.csv", "floorsheet_git_blob_sha": empty_floor_blob,
                        "floorsheet_transaction_count": 0, "daily_ohlcv_path": "data/ohlcv/2016/2016-09-03.csv",
                        "daily_ohlcv_git_blob_sha": empty_daily_blob, "daily_ohlcv_record_count": 0,
                    },
                }],
            }
            result = verify_manifest(manifest, root)
            self.assertEqual(result, {
                "historical_rows_verified": 1, "transaction_records_verified": 2,
                "duplicate_transaction_ids": 0, "non_trading_sessions_verified": 1,
            })

            relabelled_trade = deepcopy(manifest)
            relabelled_trade["records"][0]["date"] = "2016-09-13"
            relabelled_trade["floorsheet_files"][0]["date"] = "2016-09-13"
            with self.assertRaisesRegex(ValueError, "path/session mismatch"):
                verify_manifest(relabelled_trade, root)

            relabelled_exclusion = deepcopy(manifest)
            relabelled_exclusion["non_trading_sessions"][0]["date"] = "2016-09-10"
            with self.assertRaisesRegex(ValueError, "path/session mismatch"):
                verify_manifest(relabelled_exclusion, root)

            wrong_record_day = copy.deepcopy(manifest)
            wrong_record_day["records"][0]["date"] = "2016-09-13"
            wrong_record_day["floorsheet_files"][0]["date"] = "2016-09-13"
            with self.assertRaisesRegex(ValueError, "floorsheet path/session mismatch"):
                verify_manifest(wrong_record_day, root)

            wrong_exclusion_day = copy.deepcopy(manifest)
            wrong_exclusion_day["non_trading_sessions"][0]["date"] = "2016-09-10"
            with self.assertRaisesRegex(ValueError, "floorsheet_path path/session mismatch"):
                verify_manifest(wrong_exclusion_day, root)

            floor_path.write_text(
                "date,transaction_no,symbol,buyer,seller,quantity,rate,amount\n"
                "2016-09-13,101,API,1,2,5,10,50\n"
                "2016-09-13,102,API,1,2,7,12,84\n",
                encoding="utf-8",
            )
            wrong_row_date = copy.deepcopy(manifest)
            changed_blob = git_blob_sha(floor_path)
            wrong_row_date["floorsheet_files"][0]["history"]["git_blob_sha"] = changed_blob
            wrong_row_date["records"][0]["verification"]["source_git_blob_sha"] = changed_blob
            with self.assertRaisesRegex(ValueError, "floorsheet row date mismatch"):
                verify_manifest(wrong_row_date, root)


if __name__ == "__main__":
    unittest.main()

import os
from unittest.mock import patch
import httpx
import json
import tempfile
import unittest
from pathlib import Path

from build_market_date_crosscheck import _get, INDEX_RE, index_path_date, load_floorsheet_dates, validate_index_csv, ohlcv_audit_scope_status, apply_index_anomaly_quarantine


class MarketDateCrosscheckTests(unittest.TestCase):
    def test_api_token_is_not_sent_to_raw_or_other_origins(self):
        requests = []
        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={})
        with patch.dict(os.environ, {"GITHUB_TOKEN": "test-token"}), httpx.Client(
            transport=httpx.MockTransport(handler), follow_redirects=True
        ) as client:
            for url in ("https://api.github.com/repos/owner/repo",
                        "https://raw.githubusercontent.com/owner/repo/main/data",
                        "https://api.github.com.example.com/repos/owner/repo",
                        "http://api.github.com/repos/owner/repo"):
                _get(client, url)
        self.assertEqual(requests[0].headers["Authorization"], "Bearer test-token")
        self.assertTrue(all("Authorization" not in r.headers for r in requests[1:]))

    def test_api_redirect_and_rate_limit_fail_closed(self):
        for status in (302, 403):
            requests = []
            def handler(request):
                requests.append(request)
                return httpx.Response(status, headers={"Location": "https://example.com/"})
            with patch.dict(os.environ, {"GITHUB_TOKEN": "test-token"}), httpx.Client(
                transport=httpx.MockTransport(handler), follow_redirects=True
            ) as client:
                with self.assertRaises(httpx.HTTPStatusError):
                    _get(client, "https://api.github.com/repos/owner/repo")
            self.assertEqual(len(requests), 1)

    def test_index_archive_filename_pattern(self):
        self.assertEqual(INDEX_RE.fullmatch("ohlc_index/adj_2026-11-24.csv").group(1), "2026-11-24")
        self.assertIsNone(INDEX_RE.fullmatch("ohlc_index/unadj_2026-11-24.csv"))
        self.assertIsNone(index_path_date("ohlc_index/adj_2026-13-40.csv"))

    def test_valid_nepse_index_row(self):
        raw = (
            "date,symbol,open,high,low,close,volume\n"
            "2026-11-24,NEPSE_index,100,110,95,105,12345\n"
            "2026-11-24,Banking_index,200,210,190,205,500\n"
        ).encode()
        result = validate_index_csv(raw, "2026-11-24")
        self.assertTrue(result["nepse_index_row_valid"])
        self.assertEqual(result["nepse_index_rows"][0]["close"], "105")

    def test_rejects_wrong_date(self):
        raw = b"date,symbol,open,high,low,close,volume\n2026-11-23,NEPSE_index,100,110,95,105,1\n"
        result = validate_index_csv(raw, "2026-11-24")
        self.assertFalse(result["nepse_index_row_valid"])
        self.assertIn("row_1:index_row_date_mismatch", result["validation_errors"])

    def test_rejects_invalid_ohlc_bounds(self):
        raw = b"date,symbol,open,high,low,close,volume\n2026-11-24,NEPSE_index,100,99,95,105,1\n"
        result = validate_index_csv(raw, "2026-11-24")
        self.assertFalse(result["nepse_index_row_valid"])
        self.assertIn("row_1:index_high_below_ohlc", result["validation_errors"])

    def test_exact_duplicate_nepse_rows_are_preserved_and_flagged(self):
        raw = (
            "date,symbol,open,high,low,close,volume\n"
            "2026-11-24,NEPSE_index,100,110,95,105,1\n"
            "2026-11-24,NEPSE_index,100,110,95,105,1\n"
        ).encode()
        result = validate_index_csv(raw, "2026-11-24")
        self.assertFalse(result["nepse_index_row_valid"])
        self.assertEqual(result["duplicate_kind"], "exact_duplicate_rows")
        self.assertEqual(result["nepse_index_row_count"], 2)
        self.assertEqual(len(result["nepse_index_rows"]), 2)

    def test_conflicting_nepse_rows_are_preserved_and_flagged(self):
        raw = (
            "date,symbol,open,high,low,close,volume\n"
            "2026-11-24,NEPSE_index,100,110,95,105,1\n"
            "2026-11-24,NEPSE_index,100,111,95,105,2\n"
        ).encode()
        result = validate_index_csv(raw, "2026-11-24")
        self.assertFalse(result["nepse_index_row_valid"])
        self.assertEqual(result["duplicate_kind"], "conflicting_duplicate_rows")
        self.assertEqual(result["nepse_index_row_count"], 2)

    def test_ohlc_bound_anomaly_is_retained_not_silently_corrected(self):
        raw = b"date,symbol,open,high,low,close,volume\n2026-11-24,NEPSE_index,100,99.9993,95,98,1\n"
        result = validate_index_csv(raw, "2026-11-24")
        self.assertFalse(result["nepse_index_row_valid"])
        self.assertIn("row_1:index_high_below_ohlc", result["validation_errors"])
        self.assertEqual(result["nepse_index_rows"][0]["high"], "99.9993")

    def test_requires_exactly_one_nepse_index_row(self):
        raw = b"date,symbol,open,high,low,close,volume\n2026-11-24,Banking_index,100,110,95,105,1\n"
        with self.assertRaisesRegex(ValueError, "nepse_index_row_missing"):
            validate_index_csv(raw, "2026-11-24")

    def test_exact_hash_quarantine_marks_but_does_not_validate_anomaly(self):
        rows = {
            "2026-07-03": {
                "nepse_index_row_valid": False,
                "index_row_status": "row_validation_error",
                "validation_errors": ["row_1:index_high_below_ohlc"],
                "path": "ohlc_index/adj_2026-07-03.csv",
                "file_sha256": "a" * 64,
            }
        }
        manifest = {"source_repo": "socrateai-official/nepse-open-data", "source_commit_sha": "b" * 40, "quarantines": [{
            "date": "2026-07-03", "source_repo": "socrateai-official/nepse-open-data",
            "source_commit_sha": "b" * 40, "path": "ohlc_index/adj_2026-07-03.csv",
            "sha256": "a" * 64, "reason": "reviewed third-party rounding anomaly",
        }]}
        unresolved = apply_index_anomaly_quarantine(
            rows, manifest, source_commit_sha="b" * 40,
            repo="socrateai-official/nepse-open-data",
        )
        self.assertEqual(unresolved, [])
        self.assertFalse(rows["2026-07-03"]["nepse_index_row_valid"])
        self.assertEqual(rows["2026-07-03"]["quarantine_status"], "quarantined_exact_source_hash")

    def test_quarantine_does_not_apply_after_source_hash_changes(self):
        rows = {
            "2026-07-03": {
                "nepse_index_row_valid": False,
                "index_row_status": "row_validation_error",
                "validation_errors": ["row_1:index_high_below_ohlc"],
                "path": "ohlc_index/adj_2026-07-03.csv",
                "file_sha256": "c" * 64,
            }
        }
        manifest = {"source_repo": "socrateai-official/nepse-open-data", "source_commit_sha": "b" * 40, "quarantines": [{
            "date": "2026-07-03", "source_repo": "socrateai-official/nepse-open-data",
            "source_commit_sha": "b" * 40, "path": "ohlc_index/adj_2026-07-03.csv",
            "sha256": "a" * 64, "reason": "reviewed third-party rounding anomaly",
        }]}
        unresolved = apply_index_anomaly_quarantine(
            rows, manifest, source_commit_sha="b" * 40,
            repo="socrateai-official/nepse-open-data",
        )
        self.assertEqual([x["date"] for x in unresolved], ["2026-07-03"])
        self.assertEqual(rows["2026-07-03"]["quarantine_status"], "unquarantined")

    def test_quarantine_inherits_and_validates_manifest_repository(self):
        rows = {"2026-07-03": {"nepse_index_row_valid": False, "index_row_status": "row_validation_error",
            "validation_errors": ["row_1:index_high_below_ohlc"], "path": "ohlc_index/adj_2026-07-03.csv", "file_sha256": "a" * 64}}
        manifest = {"source_repo": "socrateai-official/nepse-open-data", "source_commit_sha": "b" * 40,
            "quarantines": [{"date": "2026-07-03", "source_commit_sha": "b" * 40,
                "path": "ohlc_index/adj_2026-07-03.csv", "sha256": "a" * 64, "reason": "reviewed anomaly"}]}
        unresolved = apply_index_anomaly_quarantine(rows, manifest, source_commit_sha="b" * 40, repo="socrateai-official/nepse-open-data")
        self.assertEqual(unresolved, [])
        self.assertEqual(rows["2026-07-03"]["quarantine_status"], "quarantined_exact_source_hash")

    def test_quarantine_rejects_missing_repository_identity(self):
        rows = {"2026-07-03": {"nepse_index_row_valid": False, "index_row_status": "row_validation_error",
            "validation_errors": ["row_1:index_high_below_ohlc"], "path": "ohlc_index/adj_2026-07-03.csv", "file_sha256": "a" * 64}}
        manifest = {"quarantines": [{"date": "2026-07-03", "source_commit_sha": "b" * 40,
            "path": "ohlc_index/adj_2026-07-03.csv", "sha256": "a" * 64, "reason": "reviewed anomaly"}]}
        with self.assertRaisesRegex(ValueError, "requires source_repo"):
            apply_index_anomaly_quarantine(rows, manifest, source_commit_sha="b" * 40, repo="socrateai-official/nepse-open-data")

    def test_stale_manifest_commit_preserves_diagnostic_and_leaves_anomaly_unquarantined(self):
        rows = {"2026-07-03": {
            "nepse_index_row_valid": False,
            "index_row_status": "index_high_below_ohlc",
            "validation_errors": ["index_high_below_ohlc"],
            "path": "ohlc_index/adj_2026-07-03.csv",
            "file_sha256": "c" * 64,
        }}
        manifest = {"source_repo": "socrateai-official/nepse-open-data",
            "source_commit_sha": "b" * 40, "quarantines": [{
                "date": "2026-07-03", "source_commit_sha": "b" * 40,
                "path": "ohlc_index/adj_2026-07-03.csv", "sha256": "c" * 64,
                "reason": "reviewed anomaly",
            }]}
        unresolved = apply_index_anomaly_quarantine(
            rows, manifest, source_commit_sha="d" * 40,
            repo="socrateai-official/nepse-open-data",
        )
        self.assertEqual(len(unresolved), 1)
        self.assertEqual(rows["2026-07-03"]["quarantine_status"], "unquarantined")

    def test_quarantine_rejects_manifest_repository_mismatch(self):
        with self.assertRaisesRegex(ValueError, "manifest source_repo mismatch"):
            apply_index_anomaly_quarantine({}, {"source_repo": "other/repo", "quarantines": []},
                source_commit_sha="b" * 40, repo="socrateai-official/nepse-open-data")

    def test_start_date_scope_is_preserved_in_crosscheck_rows(self):
        # A scoped OHLCV report must not turn an unaudited earlier date into
        # a false zero-source observation in the market-date cross-check.
        audit = {
            "start_date": "2015-01-01",
            "repositories": {
                "source-a": {"date_coverage": [
                    {"date": "2015-01-01", "unique_symbols": 1, "symbols": ["NABIL"]}
                ]}
            },
        }
        self.assertEqual(ohlcv_audit_scope_status(audit, "2014-12-31"), "before_audit_start_date")
        self.assertEqual(ohlcv_audit_scope_status(audit, "2015-01-01"), "within_audit_scope")
        self.assertEqual(ohlcv_audit_scope_status({}, "2014-12-31"), "scope_not_recorded")
        self.assertEqual(ohlcv_audit_scope_status({"start_date": None}, "2014-12-31"), "within_audit_scope")

    def test_floorsheet_manifest_dates_group_by_source(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "manifest.jsonl"
            path.write_text(
                json.dumps({"date": "2026-11-24", "repository": "source-a", "path": "a.csv"}) + "\n" +
                json.dumps({"date": "2026-11-24", "repository": "source-a", "path": "b.csv"}) + "\n" +
                json.dumps({"date": "2026-11-24", "repository": "source-b", "path": "c.csv"}) + "\n",
                encoding="utf-8",
            )
            result = load_floorsheet_dates([path])
            self.assertEqual(result["2026-11-24"]["source-a"], 2)
            self.assertEqual(result["2026-11-24"]["source-b"], 1)


if __name__ == "__main__":
    unittest.main()

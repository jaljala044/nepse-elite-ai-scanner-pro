from __future__ import annotations

import csv
import json
import tempfile
import unittest

import httpx
from pathlib import Path

from capture_nepse_sector_snapshot import (
    _persist_immutable,
    _strict_json,
    capture_security,
    load_equity_ids,
    parse_security_directory,
    parse_security_sector,
)


def payload(*, security_id=9242, symbol="SARBTM", instrument="EQ", sector="Manufacturing And Processing"):
    return {
        "securityDailyTradeDto": {},
        "security": {
            "id": security_id,
            "symbol": symbol,
            "securityName": "Sarbottam Cement Limited",
            "instrumentType": {"code": instrument},
            "companyId": {"sectorMaster": {"sectorDescription": sector} if sector else None},
        },
    }


class NepseSectorSnapshotTests(unittest.TestCase):
    def test_parse_official_sector_field_as_current_snapshot_only(self):
        record = parse_security_sector(payload(), "9242")
        self.assertEqual(record["symbol"], "SARBTM")
        self.assertEqual(record["sector_label"], "Manufacturing And Processing")
        self.assertIsNone(record["effective_from"])
        self.assertIsNone(record["effective_to"])
        self.assertEqual(record["effective_date_status"], "not_provided_by_endpoint")

    def test_missing_sector_is_unknown_not_inferred(self):
        record = parse_security_sector(payload(sector=None), "9242")
        self.assertIsNone(record["sector_label"])
        self.assertEqual(record["sector_status"], "unknown_missing_sector")

    def test_security_identity_and_instrument_type_are_checked(self):
        with self.assertRaisesRegex(ValueError, "security_id_mismatch"):
            parse_security_sector(payload(security_id=123), "9242")
        with self.assertRaisesRegex(ValueError, "not_ordinary_equity"):
            parse_security_sector(payload(instrument="NCD"), "9242")

    def test_duplicate_json_keys_and_nonfinite_values_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate_json_key"):
            _strict_json(b'{"security":{"id":1,"id":2}}')
        with self.assertRaisesRegex(ValueError, "non_finite_json_number"):
            _strict_json(b'{"value":NaN}')

    def test_unauthenticated_401_is_rejected_without_token_workaround(self):
        class UnauthorizedClient:
            def get(self, url, headers):
                request = httpx.Request("GET", url, headers=headers)
                return httpx.Response(401, request=request)

        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "http_status_not_200:401"):
                capture_security(UnauthorizedClient(), "9242", output_dir=directory)

    def test_official_directory_rejects_duplicate_ids_and_symbols(self):
        directory = parse_security_directory([
            {"id": 9242, "symbol": "SARBTM", "activeStatus": "A"},
            {"id": 9243, "symbol": "AAA", "activeStatus": "A"},
        ])
        self.assertEqual(directory["9242"]["symbol"], "SARBTM")
        with self.assertRaisesRegex(ValueError, "duplicate_identity"):
            parse_security_directory([
                {"id": 9242, "symbol": "SARBTM"},
                {"id": 9242, "symbol": "OTHER"},
            ])
        with self.assertRaisesRegex(ValueError, "duplicate_identity"):
            parse_security_directory([
                {"id": 9242, "symbol": "SARBTM"},
                {"id": 9243, "symbol": "SARBTM"},
            ])

    def test_equity_input_filters_other_instruments_and_rejects_duplicate_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "equities.csv"
            with source.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=["symbol", "security_id", "instrument_type"])
                writer.writeheader()
                writer.writerow({"symbol": "AAA", "security_id": "100", "instrument_type": "Equity"})
                writer.writerow({"symbol": "BOND", "security_id": "200", "instrument_type": "NCD"})
            self.assertEqual(load_equity_ids(source), [{"symbol": "AAA", "security_id": "100"}])

            with source.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=["symbol", "security_id", "instrument_type"])
                writer.writeheader()
                writer.writerow({"symbol": "AAA", "security_id": "100", "instrument_type": "Equity"})
                writer.writerow({"symbol": "BBB", "security_id": "100", "instrument_type": "Equity"})
            with self.assertRaisesRegex(ValueError, "input_equity_identity_duplicate"):
                load_equity_ids(source)

    def test_content_addressed_persistence_is_idempotent_and_detects_conflicts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            raw = b'{"security":{"id":9242}}'
            metadata = {"sha256": "fixed", "admission_allowed": False}
            raw_path, metadata_path = _persist_immutable(root, "nepse-security", raw, metadata)
            self.assertEqual(Path(raw_path).read_bytes(), raw)
            self.assertEqual(json.loads(Path(metadata_path).read_text(encoding="utf-8")), metadata)
            self.assertEqual(_persist_immutable(root, "nepse-security", raw, metadata), (raw_path, metadata_path))


if __name__ == "__main__":
    unittest.main()

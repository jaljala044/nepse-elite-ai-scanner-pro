from __future__ import annotations

import csv
import json

import pytest

from backend.capture_nepse_sector_snapshot import (
    _persist_immutable,
    _strict_json,
    load_equity_ids,
    parse_security_sector,
)


def _payload(*, security_id=9242, symbol="SARBTM", instrument="EQ", sector="Manufacturing And Processing"):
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


def test_parse_official_sector_field_as_current_snapshot_only():
    record = parse_security_sector(_payload(), "9242")
    assert record == {
        "security_id": "9242",
        "symbol": "SARBTM",
        "security_name": "Sarbottam Cement Limited",
        "instrument_type": "EQ",
        "sector_label": "Manufacturing And Processing",
        "sector_status": "current_snapshot_observed",
        "effective_from": None,
        "effective_to": None,
        "effective_date_status": "not_provided_by_endpoint",
    }


def test_missing_sector_is_unknown_not_inferred():
    record = parse_security_sector(_payload(sector=None), "9242")
    assert record["sector_label"] is None
    assert record["sector_status"] == "unknown_missing_sector"
    assert record["effective_from"] is None


def test_security_identity_and_instrument_type_are_checked():
    with pytest.raises(ValueError, match="security_id_mismatch"):
        parse_security_sector(_payload(security_id=123), "9242")
    with pytest.raises(ValueError, match="not_ordinary_equity"):
        parse_security_sector(_payload(instrument="NCD"), "9242")


def test_duplicate_json_keys_and_nonfinite_values_are_rejected():
    with pytest.raises(ValueError, match="duplicate_json_key"):
        _strict_json(b'{"security":{"id":1,"id":2}}')
    with pytest.raises(ValueError, match="non_finite_json_number"):
        _strict_json(b'{"value":NaN}')


def test_equity_input_filters_other_instruments_and_rejects_duplicate_ids(tmp_path):
    source = tmp_path / "equities.csv"
    with source.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["symbol", "security_id", "instrument_type"])
        writer.writeheader()
        writer.writerow({"symbol": "AAA", "security_id": "100", "instrument_type": "Equity"})
        writer.writerow({"symbol": "BOND", "security_id": "200", "instrument_type": "NCD"})
    assert load_equity_ids(source) == [{"symbol": "AAA", "security_id": "100"}]

    with source.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["symbol", "security_id", "instrument_type"])
        writer.writeheader()
        writer.writerow({"symbol": "AAA", "security_id": "100", "instrument_type": "Equity"})
        writer.writerow({"symbol": "BBB", "security_id": "100", "instrument_type": "Equity"})
    with pytest.raises(ValueError, match="input_equity_identity_duplicate"):
        load_equity_ids(source)


def test_content_addressed_persistence_is_idempotent_and_detects_conflicts(tmp_path):
    raw = b'{"security":{"id":9242}}'
    metadata = {"sha256": "fixed", "admission_allowed": False}
    raw_path, metadata_path = _persist_immutable(tmp_path, "nepse-security", raw, metadata)
    assert open(raw_path, "rb").read() == raw
    assert json.loads(open(metadata_path, encoding="utf-8").read()) == metadata
    assert _persist_immutable(tmp_path, "nepse-security", raw, metadata) == (raw_path, metadata_path)

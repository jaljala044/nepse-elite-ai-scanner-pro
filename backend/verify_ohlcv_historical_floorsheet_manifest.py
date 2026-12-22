#!/usr/bin/env python3
"""Verify pinned historical NEPSE floorsheet reconstructions without modifying source data."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any


def git_blob_sha(path: Path) -> str:
    content = path.read_bytes()
    header = f"blob {len(content)}\0".encode("ascii")
    return hashlib.sha1(header + content).hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", newline="", encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def assert_session_path(value: str, day: str, label: str) -> Path:
    path = Path(value)
    if path.name != f"{day}.csv" or path.parent.name != day[:4]:
        raise ValueError(f"{label} path/session mismatch for {day}: {value}")
    return path


def reconstruct_records(rows: list[dict[str, str]]) -> dict[str, Any]:
    ids = [row["transaction_no"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate transaction IDs")
    ordered = sorted(rows, key=lambda row: int(row["transaction_no"]))
    if not ordered:
        raise ValueError("no transaction records")
    rates = [Decimal(row["rate"]) for row in ordered]
    quantities = [int(row["quantity"]) for row in ordered]
    amounts = [Decimal(row["amount"]) for row in ordered]
    return {
        "open": format(rates[0], "f"),
        "high": format(max(rates), "f"),
        "low": format(min(rates), "f"),
        "close": format(rates[-1], "f"),
        "volume": sum(quantities),
        "trades": len(ordered),
        "total_amount": format(sum(amounts), "f"),
        "first_transaction_no": ordered[0]["transaction_no"],
        "last_transaction_no": ordered[-1]["transaction_no"],
    }


def verify_manifest(manifest: dict[str, Any], source_root: Path) -> dict[str, int]:
    source = manifest["source_repositories"]["history"]
    commit = source["commit_sha"]
    if commit != "c87b9d774fdd3ee46c3e96af9b72c810347ef47f":
        raise ValueError(f"unexpected historical source commit: {commit}")

    files = {}
    for item in manifest["floorsheet_files"]:
        day = item["date"]
        if day in files:
            raise ValueError(f"duplicate floorsheet manifest date: {day}")
        files[day] = item["history"]
    for record in manifest["records"]:
        day = record["date"]
        verification = record["verification"]
        if verification["source_commit_sha"] != commit:
            raise ValueError(f"source commit mismatch for {record['symbol']} {day}")
        source_file = files[day]
        if source_file["path"] != verification["source_path"] or source_file["git_blob_sha"] != verification["source_git_blob_sha"]:
            raise ValueError(f"file pin mismatch for {record['symbol']} {day}")
        dated_path = assert_session_path(source_file["path"], day, "floorsheet")
        path = source_root / str(dated_path)
        if git_blob_sha(path) != source_file["git_blob_sha"]:
            raise ValueError(f"Git blob SHA mismatch: {source_file['path']}")
        source_rows = read_csv(path)
        for source_row in source_rows:
            source_day = (source_row.get("date") or source_row.get("Date") or source_row.get("trade_date") or "").strip()
            if source_day and source_day != day:
                raise ValueError(f"floorsheet row date mismatch for {record['symbol']} {day}: {source_day}")
        rows = [row for row in source_rows if row["symbol"] == record["symbol"]]
        if not rows:
            raise ValueError(f"no floorsheet transactions for {record['symbol']} {day}")
        actual = reconstruct_records(rows)
        expected = record["reconstructed_from_floorsheets"]
        for field in ("open", "high", "low", "close"):
            if Decimal(actual[field]) != Decimal(str(expected[field])):
                raise ValueError(f"{field} mismatch for {record['symbol']} {day}: {actual[field]} != {expected[field]}")
        if actual["volume"] != expected["volume"] or actual["trades"] != expected["trades"]:
            raise ValueError(f"volume/trade count mismatch for {record['symbol']} {day}")
        if actual["total_amount"] != str(verification["total_amount"]):
            if Decimal(actual["total_amount"]) != Decimal(str(verification["total_amount"])):
                raise ValueError(f"amount mismatch for {record['symbol']} {day}")
        if actual["trades"] != verification["matched_trade_count"] or actual["volume"] != verification["volume_sum"]:
            raise ValueError(f"manifest totals mismatch for {record['symbol']} {day}")
        if actual["first_transaction_no"] != verification["first_transaction_no"] or actual["last_transaction_no"] != verification["last_transaction_no"]:
            raise ValueError(f"transaction range mismatch for {record['symbol']} {day}")

    for item in manifest.get("non_trading_sessions", []):
        day = item["date"]
        evidence = item["history_source"]
        if date.fromisoformat(day).weekday() != 5:
            raise ValueError(f"non-trading date is not Saturday: {day}")
        for path_key, hash_key, count_key in (
            ("floorsheet_path", "floorsheet_git_blob_sha", "floorsheet_transaction_count"),
            ("daily_ohlcv_path", "daily_ohlcv_git_blob_sha", "daily_ohlcv_record_count"),
        ):
            dated_path = assert_session_path(evidence[path_key], day, path_key)
            expected_root = "floorsheet" if path_key == "floorsheet_path" else "ohlcv"
            expected_path = Path("data") / expected_root / day[:4] / f"{day}.csv"
            if dated_path != expected_path:
                label = "floorsheet" if expected_root == "floorsheet" else "daily OHLCV"
                raise ValueError(f"{label} evidence path must be {expected_path}: {dated_path}")
            path = source_root / str(dated_path)
            if git_blob_sha(path) != evidence[hash_key]:
                raise ValueError(f"non-trading file Git blob SHA mismatch: {evidence[path_key]}")
            if read_csv(path) or evidence[count_key] != 0:
                raise ValueError(f"non-trading file contains rows: {evidence[path_key]}")

    return {
        "historical_rows_verified": len(manifest["records"]),
        "transaction_records_verified": sum(item["verification"]["matched_trade_count"] for item in manifest["records"]),
        "duplicate_transaction_ids": sum(item["verification"]["duplicate_transaction_ids"] for item in manifest["records"]),
        "non_trading_sessions_verified": len(manifest.get("non_trading_sessions", [])),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    args = parser.parse_args()
    result = verify_manifest(json.loads(args.manifest.read_text(encoding="utf-8")), args.source_root)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Field-scope invalid OHLC rows against a pinned historical NEPSE daily-price archive.

The secondary archive has max/min/close/volume/trade-count fields but no open.
This tool never resolves the open field or changes source/canonical data.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

SOURCE_COMMIT = "244b9225ebf73bc84c043691f3ab9751e4415e69"
SOURCE_REPOSITORY = "sarojrana/nepse-data"
SOURCE_START = date(2000, 1, 1)
SOURCE_END = date(2021, 12, 31)
EXPECTED_GIT_BLOBS = {
    "AHPC": "2aaa11ea331dd1f596bcb64de0d14c46841189c2",
    "API": "936cc9348dc2b377cbbd04c64eb2a4c0a17c64a6",
    "CHL": "a5a082afe4963624d220a9229b7330f6a3b9b546",
    "HIDCL": "409844b0b8f6ad05aef32b97fe7f1ea88bfe1540",
    "KEF": "7548efa8a312f2685f595ed972d85a59456265ce",
    "MERO": "af4c8b29054e01de1f98a0d4039d05ad63b68c1b",
    "RADHI": "a1b991f679a842e24e767980c4bd82a0ec802391",
    "SKBBL": "fbe0c7d0383acd0ed12436fbab930c14d345090f",
    "SPDL": "d46dfdb8797f75c94abc7fa9d5946ab7551c6de9",
    "UNHPL": "72a6c87a9a7462efa417743525305404496d7ca5",
}


def _decimal(value: Any):
    from decimal import Decimal, InvalidOperation
    try:
        result = Decimal(str(value).strip())
        return result if result.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def git_blob_sha1(content: bytes) -> str:
    header = f"blob {len(content)}\0".encode("ascii")
    return hashlib.sha1(header + content).hexdigest()


def _load_source(path: Path, symbol: str, expected_blob_shas: dict[str, str]):
    raw = path.read_bytes()
    blob_sha = git_blob_sha1(raw)
    expected = expected_blob_shas.get(symbol)
    if expected and blob_sha != expected:
        raise ValueError(f"pinned secondary source blob mismatch for {symbol}: {blob_sha}")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {
            "Date", "Total Transactions", "Total Traded Shares",
            "Max. Price", "Min. Price", "Close Price",
        }
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"secondary source schema invalid for {symbol}")
        by_date: dict[str, list[dict[str, str]]] = {}
        for row in reader:
            by_date.setdefault(row["Date"].strip(), []).append(row)
    return by_date, hashlib.sha256(raw).hexdigest(), blob_sha


def reconcile(
    audit_report: dict[str, Any],
    source_root: Path,
    *,
    expected_blob_shas: dict[str, str] | None = None,
) -> dict[str, Any]:
    expected_blob_shas = EXPECTED_GIT_BLOBS if expected_blob_shas is None else expected_blob_shas
    repository = audit_report.get("repositories", {}).get("jaljala044/nepse-smc-data")
    if not isinstance(repository, dict):
        raise ValueError("pinned SMC repository audit missing")
    source_commit = repository.get("commit_sha")
    if not isinstance(source_commit, str) or len(source_commit) != 40:
        raise ValueError("pinned SMC source commit missing")
    loaded: dict[str, tuple[dict[str, list[dict[str, str]]], str, str]] = {}
    output: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()

    for file_audit in repository.get("files", []):
        symbol = str(file_audit.get("symbol", "")).upper()
        invalid_rows = file_audit.get("invalid_rows", [])
        if not invalid_rows:
            continue
        source_path = source_root / f"{symbol}_2000-01-01_2021-12-31.csv"
        for invalid in invalid_rows:
            emitted_detail = False
            raw_row = invalid.get("row") or {}
            day = str(raw_row.get("Date", ""))
            try:
                parsed_day = date.fromisoformat(day)
            except ValueError:
                status = "invalid_source_date"
                parsed_day = None
            if parsed_day is not None and not (SOURCE_START <= parsed_day <= SOURCE_END):
                status = "outside_secondary_source_date_coverage"
            elif parsed_day is None:
                pass
            elif not source_path.is_file():
                status = "secondary_symbol_file_missing"
            else:
                if symbol not in loaded:
                    loaded[symbol] = _load_source(source_path, symbol, expected_blob_shas)
                by_date, file_sha256, blob_sha = loaded[symbol]
                matches = by_date.get(day, [])
                if not matches:
                    status = "secondary_date_row_missing"
                else:
                    signature_fields = (
                        "Total Transactions", "Total Traded Shares",
                        "Max. Price", "Min. Price", "Close Price",
                    )
                    signatures = {
                        tuple(_decimal(item.get(field)) for field in signature_fields)
                        for item in matches
                    }
                    if len(matches) > 1 and len(signatures) > 1:
                        status = "secondary_date_duplicate_ambiguous"
                        output.append({
                            "symbol": symbol,
                            "trade_date": day,
                            "smc_source_commit": source_commit,
                            "smc_source_path": file_audit.get("path"),
                            "smc_source_file_sha256": file_audit.get("sha256"),
                            "smc_source_csv_line": invalid.get("line"),
                            "smc_raw_ohlcv": raw_row,
                            "secondary_source_repository": SOURCE_REPOSITORY,
                            "secondary_source_commit": SOURCE_COMMIT,
                            "secondary_source_path": f"data/{symbol}_2000-01-01_2021-12-31.csv",
                            "secondary_source_file_sha256": file_sha256,
                            "secondary_source_git_blob_sha1": blob_sha,
                            "secondary_duplicate_count": len(matches),
                            "secondary_rows": [
                                {
                                    "total_transactions": item.get("Total Transactions"),
                                    "volume": item.get("Total Traded Shares"),
                                    "high": item.get("Max. Price"),
                                    "low": item.get("Min. Price"),
                                    "close": item.get("Close Price"),
                                    "open": None,
                                }
                                for item in matches
                            ],
                            "open_status": "not_provided_by_secondary_source",
                            "status": status,
                            "canonical_promotion_allowed": False,
                            "training_use_allowed": False,
                            "production_use_allowed": False,
                        })
                        emitted_detail = True
                    else:
                        alt = matches[0]
                        comparisons = {
                            "high": _decimal(raw_row.get("High")) == _decimal(alt.get("Max. Price")),
                            "low": _decimal(raw_row.get("Low")) == _decimal(alt.get("Min. Price")),
                            "close": _decimal(raw_row.get("Close")) == _decimal(alt.get("Close Price")),
                            "volume": _decimal(raw_row.get("Volume")) == _decimal(alt.get("Total Traded Shares")),
                        }
                        if len(matches) > 1:
                            status = (
                                "secondary_duplicate_identical_rows"
                                if all(comparisons.values())
                                else "secondary_duplicate_identical_rows_field_conflict"
                            )
                        else:
                            status = (
                                "secondary_non_open_fields_match_open_unresolved"
                                if all(comparisons.values())
                                else "secondary_non_open_fields_conflict"
                            )
                        output.append({
                            "symbol": symbol,
                            "trade_date": day,
                            "smc_source_commit": source_commit,
                            "smc_source_path": file_audit.get("path"),
                            "smc_source_file_sha256": file_audit.get("sha256"),
                            "smc_source_csv_line": invalid.get("line"),
                            "smc_raw_ohlcv": raw_row,
                            "secondary_source_repository": SOURCE_REPOSITORY,
                            "secondary_source_commit": SOURCE_COMMIT,
                            "secondary_source_path": f"data/{symbol}_2000-01-01_2021-12-31.csv",
                            "secondary_source_file_sha256": file_sha256,
                            "secondary_source_git_blob_sha1": blob_sha,
                            "secondary_duplicate_count": len(matches),
                            "secondary_values": {
                                "total_transactions": alt.get("Total Transactions"),
                                "volume": alt.get("Total Traded Shares"),
                                "high": alt.get("Max. Price"),
                                "low": alt.get("Min. Price"),
                                "close": alt.get("Close Price"),
                                "open": None,
                            },
                            "secondary_rows": [
                                {
                                    "total_transactions": item.get("Total Transactions"),
                                    "volume": item.get("Total Traded Shares"),
                                    "high": item.get("Max. Price"),
                                    "low": item.get("Min. Price"),
                                    "close": item.get("Close Price"),
                                    "open": None,
                                }
                                for item in matches
                            ],
                            "field_matches": comparisons,
                            "open_status": "not_provided_by_secondary_source",
                            "status": status,
                            "canonical_promotion_allowed": False,
                            "training_use_allowed": False,
                            "production_use_allowed": False,
                        })
                        emitted_detail = True
            counts[status] += 1
            if status != "outside_secondary_source_date_coverage" and status != "invalid_source_date" and not emitted_detail:
                output.append({
                        "symbol": symbol,
                        "trade_date": day,
                        "smc_source_commit": source_commit,
                        "smc_source_path": file_audit.get("path"),
                        "smc_source_file_sha256": file_audit.get("sha256"),
                        "smc_source_csv_line": invalid.get("line"),
                        "smc_raw_ohlcv": raw_row,
                        "secondary_source_repository": SOURCE_REPOSITORY,
                        "secondary_source_commit": SOURCE_COMMIT,
                        "secondary_source_path": f"data/{symbol}_2000-01-01_2021-12-31.csv",
                        "status": status,
                        "open_status": "not_verified",
                        "canonical_promotion_allowed": False,
                        "training_use_allowed": False,
                        "production_use_allowed": False,
                    })

    output.sort(key=lambda row: (row["symbol"], row["trade_date"], row.get("smc_source_csv_line") or 0))
    return {
        "schema_version": "1.0",
        "mode": "secondary_field_crosscheck_only_no_source_mutation",
        "source": {"repository": SOURCE_REPOSITORY, "commit_sha": SOURCE_COMMIT, "smc_commit": source_commit},
        "counts": {
            "invalid_smc_rows": sum(len(item.get("invalid_rows", [])) for item in repository.get("files", [])),
            "rows_by_status": dict(sorted(counts.items())),
            "secondary_non_open_fields_match": counts["secondary_non_open_fields_match_open_unresolved"],
            "open_field_resolved": 0,
        },
        "rows": output,
        "limitations": [
            "The secondary archive contains max/min/close/volume/trade-count, but no open field.",
            "Matching secondary fields corroborate only the listed fields; they do not resolve open or certify the record as exchange-origin.",
            "No raw OHLCV row is changed and no canonical, training, or production promotion is authorized.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-report", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = reconcile(json.loads(args.audit_report.read_text(encoding="utf-8")), args.source_root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report["counts"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

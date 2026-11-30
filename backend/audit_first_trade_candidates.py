#!/usr/bin/env python3
"""Produce research-only earliest-positive-volume candidates from daily CSVs.

The earliest observed positive-volume row is not a listing date, first trade
date, or verified lifecycle start. Archive boundaries, invalid OHLC rows,
duplicates and source disagreements remain explicit.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

REQUIRED = {"symbol", "date", "volume"}
OHLC = ("open", "high", "low", "close")


def _input_hash(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _decimal(value: str, field: str, *, positive: bool = False) -> Decimal:
    try:
        number = Decimal(value.replace(",", ""))
    except (InvalidOperation, AttributeError) as exc:
        raise ValueError(f"{field}_not_numeric") from exc
    if not number.is_finite() or (number <= 0 if positive else number < 0):
        raise ValueError(f"{field}_outside_allowed_range")
    return number


def _read_source(path: str | Path, source_id_override: str | None) -> tuple[list[dict], dict]:
    source_path = Path(path)
    if source_id_override is not None and not source_id_override.strip():
        raise ValueError("source_id override must be non-empty")
    digest, byte_count = _input_hash(source_path)
    rows = []
    observed_source_ids = set()
    with source_path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        headers = set(reader.fieldnames or [])
        missing = REQUIRED - headers
        if missing:
            raise ValueError(f"{source_path}: missing columns: " + ", ".join(sorted(missing)))
        has_ohlc = all(field in headers for field in OHLC)
        has_any_ohlc = any(field in headers for field in OHLC)
        for line, raw in enumerate(reader, 2):
            try:
                if None in raw:
                    raise ValueError("extra_unmapped_columns")
                symbol = (raw.get("symbol") or "").strip().upper()
                embedded_source_id = (raw.get("source_id") or "").strip()
                if source_id_override and embedded_source_id and embedded_source_id != source_id_override:
                    raise ValueError("source_id_column_conflicts_with_override")
                source_id = source_id_override or embedded_source_id
                if not symbol or not source_id:
                    raise ValueError("source_id_and_symbol_required")
                day = (raw.get("date") or "").strip()
                date.fromisoformat(day)
                volume = _decimal((raw.get("volume") or "").strip(), "volume")
                ohlc_valid = None
                ohlc_reason = "ohlc_fields_not_supplied"
                ohlc_values = None
                if has_ohlc:
                    raw_ohlc = {field: (raw.get(field) or "").strip() for field in OHLC}
                    if any(value == "" for value in raw_ohlc.values()):
                        ohlc_reason = "ohlc_values_missing"
                    else:
                        ohlc_values = {
                            field: _decimal(raw_ohlc[field], field) for field in OHLC
                        }
                        high, low = ohlc_values["high"], ohlc_values["low"]
                        if any(value <= 0 for value in ohlc_values.values()):
                            ohlc_valid, ohlc_reason = False, "non_positive_ohlc_price"
                        elif high < max(ohlc_values["open"], ohlc_values["close"], low) or low > min(
                            ohlc_values["open"], ohlc_values["close"], high
                        ):
                            ohlc_valid, ohlc_reason = False, "invalid_ohlc_geometry"
                        else:
                            ohlc_valid, ohlc_reason = True, "valid_ohlc_geometry"
                elif has_any_ohlc:
                    ohlc_reason = "partial_ohlc_fields"
                observed_source_ids.add(source_id)
                if len(observed_source_ids) > 1:
                    raise ValueError("multiple_source_ids_in_one_input_file")
                rows.append({
                    "source_id": source_id, "symbol": symbol, "date": day,
                    "volume": volume, "ohlc_valid": ohlc_valid,
                    "ohlc_reason": ohlc_reason,
                    "ohlc_values": ({key: str(value) for key, value in ohlc_values.items()}
                                    if ohlc_values else None),
                    "source_row_number": line,
                })
            except (ValueError, TypeError) as exc:
                raise ValueError(f"{source_path}:{line}: {exc}") from exc
    if not rows:
        raise ValueError(f"{source_path}: no rows to audit")
    return rows, {
        "source_id": source_id_override or rows[0]["source_id"],
        "path": str(source_path), "byte_count": byte_count, "sha256": digest,
    }


def _candidate(rows: list[dict]) -> dict[str, Any]:
    ordered = sorted(rows, key=lambda row: (row["date"], row["source_row_number"]))
    dates = [row["date"] for row in ordered]
    counts = defaultdict(int)
    for day in dates:
        counts[day] += 1
    duplicates = sorted(day for day, count in counts.items() if count > 1)
    positive = [row for row in ordered if row["volume"] > 0]
    if not positive:
        first_date = None
        first_rows = []
        bar_valid = None
        classification = "no_positive_volume_observed"
    else:
        first_date = positive[0]["date"]
        first_rows = [row for row in positive if row["date"] == first_date]
        if len(first_rows) > 1 or first_date in duplicates:
            bar_valid = None
            classification = "duplicate_first_positive_date_rows_review_required"
        elif first_rows[0]["ohlc_valid"] is False:
            bar_valid = False
            classification = "positive_volume_on_invalid_ohlc_bar"
        elif first_rows[0]["ohlc_valid"] is None:
            bar_valid = None
            classification = "positive_volume_ohlc_unverified"
        elif first_date == dates[0]:
            bar_valid = True
            classification = "archive_boundary_first_positive_candidate"
        else:
            bar_valid = True
            classification = "positive_volume_after_earlier_archive_rows"

    return {
        "source_id": ordered[0]["source_id"],
        "symbol": ordered[0]["symbol"],
        "first_available_archive_date": dates[0],
        "last_available_archive_date": dates[-1],
        "archive_row_count": len(ordered),
        "unique_archive_date_count": len(set(dates)),
        "duplicate_archive_dates": duplicates,
        "first_positive_volume_date": first_date,
        "first_positive_volume_row_count": len(first_rows),
        "first_positive_volume_bar_valid": bar_valid,
        "first_positive_volume_bar_reason": first_rows[0]["ohlc_reason"] if len(first_rows) == 1 else None,
        "first_positive_volume_rows": [
            {
                "date": row["date"], "volume_shares": str(row["volume"]),
                "ohlc_valid": row["ohlc_valid"], "ohlc_reason": row["ohlc_reason"],
                "ohlc_values": row["ohlc_values"], "source_row_number": row["source_row_number"],
            } for row in first_rows
        ],
        "candidate_classification": classification,
        "source_completeness": "not_assessed",
        "lifecycle_valid_from_inferred": False,
        "first_trade_verified": False,
    }


def audit_first_trade_candidates(paths: list[str | Path],
                                 source_ids: list[str | None] | None = None) -> dict[str, Any]:
    if not paths:
        raise ValueError("at least one source CSV is required")
    if source_ids is None:
        source_ids = [None] * len(paths)
    if len(source_ids) != len(paths):
        raise ValueError("source_ids must align one-to-one with input paths")

    all_rows, file_manifest = [], []
    for path, source_id in zip(paths, source_ids):
        rows, metadata = _read_source(path, source_id)
        all_rows.extend(rows)
        file_manifest.append(metadata)

    by_source_symbol = defaultdict(list)
    by_symbol = defaultdict(dict)
    for row in all_rows:
        by_source_symbol[(row["source_id"], row["symbol"])].append(row)
    candidates = [
        _candidate(rows) for _, rows in sorted(by_source_symbol.items())
    ]
    for item in candidates:
        by_symbol[item["symbol"]][item["source_id"]] = item["first_positive_volume_date"]

    cross_source = []
    for symbol, source_dates in sorted(by_symbol.items()):
        values = list(source_dates.values())
        observed = [value for value in values if value is not None]
        if len(source_dates) < 2:
            classification = "single_source_only_no_crosscheck"
            agreement = None
        elif len(observed) != len(values):
            classification = "insufficient_positive_volume_observations"
            agreement = None
        elif len(set(observed)) == 1:
            classification = "secondary_source_date_agreement_not_verification"
            agreement = True
        else:
            classification = "source_first_positive_date_conflict"
            agreement = False
        cross_source.append({
            "symbol": symbol, "source_first_positive_dates": dict(sorted(source_dates.items())),
            "date_agreement": agreement, "classification": classification,
        })

    return {
        "input_files": file_manifest,
        "source_symbol_candidate_count": len(candidates),
        "candidates": candidates,
        "cross_source_symbol_count": len(cross_source),
        "cross_source_date_comparison": cross_source,
        "promotion_allowed": False,
        "lifecycle_valid_from_inferred": False,
        "first_trade_verified": False,
        "policy": "earliest_positive_volume_is_research_candidate_not_listing_or_verified_first_trade",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", action="append", required=True,
                        help="CSV path, or source_id=CSV path when no source_id column exists")
    parser.add_argument("--output", type=Path, default=Path("data/reports/first-trade-candidates.json"))
    args = parser.parse_args()
    paths, source_ids = [], []
    for value in args.input:
        if "=" in value:
            source_id, path = value.split("=", 1)
            paths.append(Path(path))
            source_ids.append(source_id.strip())
        else:
            paths.append(Path(value))
            source_ids.append(None)
    report = audit_first_trade_candidates(paths, source_ids)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "source_symbol_candidate_count": report["source_symbol_candidate_count"],
        "cross_source_symbol_count": report["cross_source_symbol_count"],
        "promotion_allowed": report["promotion_allowed"],
        "lifecycle_valid_from_inferred": report["lifecycle_valid_from_inferred"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Reconcile source-specific daily OHLCV counts, volume, turnover and row values.

Volume (shares) and turnover (NPR) are separate measures. Missing turnover is
never converted to zero and never inferred from volume. The report preserves
both sources and never selects a canonical winner.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

REQUIRED = {"source_id", "symbol", "date", "open", "high", "low", "close", "volume"}
REQUIRED_BASE = REQUIRED - {"source_id"}
OPTIONAL = {"turnover"}
PRICE_VOLUME_FIELDS = ("open", "high", "low", "close", "volume")
HCLV_FIELDS = ("high", "low", "close", "volume")


def _input_file_manifest(paths: list[str | Path], source_ids: list[str | None]) -> list[dict]:
    manifest = []
    for source_path, source_id_override in zip(paths, source_ids):
        path = Path(source_path)
        digest = hashlib.sha256()
        byte_count = 0
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
                byte_count += len(chunk)
        source_id = source_id_override
        if source_id is None:
            with path.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                first = next(reader, None)
                source_id = (first or {}).get("source_id")
        manifest.append({
            "source_id": source_id,
            "path": str(path),
            "byte_count": byte_count,
            "sha256": digest.hexdigest(),
        })
    return manifest


def _read_rows(paths: list[str | Path], source_ids: list[str | None] | None = None) -> list[dict]:
    rows = []
    if source_ids is None:
        source_ids = [None] * len(paths)
    if len(source_ids) != len(paths):
        raise ValueError("source_ids must align one-to-one with input paths")
    for source_path, source_id_override in zip(paths, source_ids):
        source_row_start = len(rows)
        if source_id_override is not None and not source_id_override.strip():
            raise ValueError("source_id override must be non-empty")
        with Path(source_path).open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            headers = reader.fieldnames or []
            if len(headers) != len(set(headers)):
                raise ValueError(f"{source_path}: duplicate CSV headers are not allowed")
            missing = REQUIRED_BASE - set(headers)
            if "source_id" not in headers and not source_id_override:
                missing.add("source_id")
            extra = set(headers) - REQUIRED - OPTIONAL
            if missing:
                raise ValueError(f"{source_path}: missing columns: " + ", ".join(sorted(missing)))
            if extra:
                raise ValueError(f"{source_path}: unsupported columns: " + ", ".join(sorted(extra)))
            for line, raw in enumerate(reader, 2):
                try:
                    if None in raw:
                        raise ValueError("extra_unmapped_columns")
                    item = {key: (raw.get(key) or "").strip()
                            for key in (REQUIRED & set(headers)) | (OPTIONAL & set(headers))}
                    if source_id_override:
                        if item.get("source_id") and item["source_id"] != source_id_override:
                            raise ValueError("source_id column conflicts with explicit input source ID")
                        item["source_id"] = source_id_override
                    item["source_row_number"] = line
                    if not item["source_id"] or not item["symbol"]:
                        raise ValueError("source_id and symbol are required")
                    item["symbol"] = item["symbol"].upper()
                    date.fromisoformat(item["date"])
                    for field in PRICE_VOLUME_FIELDS:
                        value = Decimal(item[field].replace(",", ""))
                        if not value.is_finite():
                            raise ValueError(f"{field} must be finite")
                        item[field] = value
                    if item["volume"] < 0 or any(
                        item[field] <= 0 for field in ("open", "high", "low", "close")
                    ):
                        raise ValueError("prices must be positive and volume non-negative")
                    if (item["high"] < max(item["open"], item["close"], item["low"])
                            or item["low"] > min(item["open"], item["close"], item["high"])):
                        raise ValueError("invalid_ohlc_bounds")
                    turnover = item.get("turnover", "")
                    if turnover == "":
                        item["turnover"] = None
                    else:
                        amount = Decimal(turnover.replace(",", ""))
                        if not amount.is_finite() or amount < 0:
                            raise ValueError("turnover must be finite and non-negative NPR")
                        item["turnover"] = amount
                except (InvalidOperation, ValueError) as exc:
                    raise ValueError(f"{source_path}:{line}: {exc}") from exc
                rows.append(item)
        if len(rows) == source_row_start and not source_id_override:
            raise ValueError(f"{source_path}: empty input requires an explicit source_id for missing-row reconciliation")
    return rows


def _decimal_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    normalized = value.normalize()
    return format(normalized, "f") if normalized else "0"


def _compare_values(by_source: dict[str, list[dict]], fields: tuple[str, ...]) -> tuple[list[str], dict]:
    matched, differences = [], {}
    for field in fields:
        values = {source: _decimal_text(rows[0][field]) for source, rows in by_source.items()}
        if len(set(values.values())) == 1:
            matched.append(field)
        else:
            differences[field] = values
    return matched, differences


def reconcile_ohlcv_sources(paths: list[str | Path], control_path: str | Path | None = None,
                            source_ids: list[str | None] | None = None) -> dict[str, Any]:
    if not paths:
        raise ValueError("at least one source CSV is required")
    input_file_manifest = _input_file_manifest(paths, source_ids or [None] * len(paths))
    rows = _read_rows(paths, source_ids)
    by_source_day = defaultdict(list)
    by_day_symbol = defaultdict(list)
    for row in rows:
        by_source_day[(row["source_id"], row["date"])].append(row)
        by_day_symbol[(row["date"], row["symbol"])].append(row)

    daily = []
    duplicates = []
    for (source_id, day), group in sorted(by_source_day.items()):
        symbols = [row["symbol"] for row in group]
        duplicate_symbols = sorted(symbol for symbol, count in Counter(symbols).items() if count > 1)
        for symbol in duplicate_symbols:
            duplicates.append({"source_id": source_id, "date": day, "symbol": symbol,
                               "row_count": symbols.count(symbol)})
        turnover_values = [row["turnover"] for row in group]
        turnover_complete = all(value is not None for value in turnover_values)
        daily.append({
            "source_id": source_id, "date": day,
            "row_count": len(group), "unique_symbol_count": len(set(symbols)),
            "total_volume": str(sum((row["volume"] for row in group), Decimal("0"))),
            "turnover_row_count": sum(value is not None for value in turnover_values),
            "turnover_complete": turnover_complete,
            "total_turnover_npr": (
                str(sum(turnover_values, Decimal("0"))) if turnover_complete else None
            ),
            "duplicate_symbols": duplicate_symbols,
        })

    cross_source = []
    for (day, symbol), group in sorted(by_day_symbol.items()):
        by_source = defaultdict(list)
        for row in group:
            by_source[row["source_id"]].append(row)
        if len(by_source) < 2:
            continue
        source_ids = sorted(by_source)
        if any(len(by_source[source_id]) != 1 for source_id in source_ids):
            classification = "duplicate_within_source"
            matched_fields, field_differences = [], {}
        else:
            matched_fields, field_differences = _compare_values(by_source, PRICE_VOLUME_FIELDS)
            if len(matched_fields) == len(PRICE_VOLUME_FIELDS):
                classification = "exact_cross_source_match"
            elif all(field in matched_fields for field in HCLV_FIELDS):
                classification = "exact_hclv_open_difference"
            elif matched_fields:
                classification = "partial_cross_source_match"
            else:
                classification = "cross_source_conflict"

        turnover_values = {
            source_id: _decimal_text(by_source[source_id][0]["turnover"])
            for source_id in source_ids
        } if all(len(by_source[source_id]) == 1 for source_id in source_ids) else {}
        turnover_comparable = bool(turnover_values) and all(
            value is not None for value in turnover_values.values()
        )
        turnover_equal = (
            len(set(turnover_values.values())) == 1 if turnover_comparable else None
        )
        cross_source.append({
            "date": day, "symbol": symbol, "classification": classification,
            "matched_fields": matched_fields,
            "field_differences": field_differences,
            "hclv_exact": all(field in matched_fields for field in HCLV_FIELDS),
            "ohlcv_exact": len(matched_fields) == len(PRICE_VOLUME_FIELDS),
            "turnover_comparable": turnover_comparable,
            "turnover_equal": turnover_equal,
            "turnover_values_npr": turnover_values,
            "source_ids": source_ids,
            "source_values": {
                source_id: [
                    {field: _decimal_text(row[field]) for field in PRICE_VOLUME_FIELDS}
                    | {"turnover_npr": _decimal_text(row["turnover"])}
                    for row in by_source[source_id]
                ] for source_id in source_ids
            },
        })

    control_results = []
    if control_path:
        with Path(control_path).open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            headers = reader.fieldnames or []
            if len(headers) != len(set(headers)):
                raise ValueError("control file has duplicate CSV headers")
            required = {"source_id", "date", "row_count", "total_volume"}
            missing = required - set(headers)
            extra = set(headers) - required - {"total_turnover_npr"}
            if missing or extra:
                raise ValueError(
                    "control file columns invalid; missing="
                    + ", ".join(sorted(missing)) + "; extra=" + ", ".join(sorted(extra))
                )
            controls = {}
            for line, row in enumerate(reader, 2):
                if None in row:
                    raise ValueError(f"control line {line}: extra_unmapped_columns")
                source_id, day = (row["source_id"] or "").strip(), (row["date"] or "").strip()
                if not source_id or not day:
                    raise ValueError(f"control line {line}: source_id and date are required")
                try:
                    date.fromisoformat(day)
                    row_count = int(row["row_count"])
                    total_volume = Decimal(row["total_volume"])
                    raw_turnover = (row.get("total_turnover_npr") or "").strip()
                    total_turnover = Decimal(raw_turnover) if raw_turnover else None
                except (TypeError, ValueError, InvalidOperation) as exc:
                    raise ValueError(f"control line {line}: invalid date or numeric control") from exc
                if row_count < 0 or str(row_count) != str(row["row_count"]).strip():
                    raise ValueError(f"control line {line}: row_count must be a non-negative integer")
                if not total_volume.is_finite() or total_volume < 0:
                    raise ValueError(f"control line {line}: total_volume must be finite and non-negative")
                if total_turnover is not None and (not total_turnover.is_finite() or total_turnover < 0):
                    raise ValueError(f"control line {line}: total_turnover_npr must be finite and non-negative")
                key = (source_id, day)
                if key in controls:
                    raise ValueError(f"control line {line}: duplicate source/date")
                controls[key] = (row_count, total_volume, total_turnover)
        daily_keys = set()
        for item in daily:
            key = (item["source_id"], item["date"])
            daily_keys.add(key)
            expected = controls.get(key)
            differences = []
            if expected is None:
                differences.append("missing_control_total")
            else:
                if item["row_count"] != expected[0]:
                    differences.append("row_count")
                if Decimal(item["total_volume"]) != expected[1]:
                    differences.append("total_volume")
                if expected[2] is not None:
                    if not item["turnover_complete"]:
                        differences.append("turnover_not_completely_observed")
                    elif Decimal(item["total_turnover_npr"]) != expected[2]:
                        differences.append("total_turnover_npr")
            control_results.append({"source_id": key[0], "date": key[1],
                                    "differences": differences,
                                    "status": "passed" if not differences else "failed"})
        for key in sorted(set(controls) - daily_keys):
            control_results.append({"source_id": key[0], "date": key[1],
                                    "differences": ["missing_source_rows"], "status": "failed"})
    return {
        "input_files": input_file_manifest,
        "source_date_count": len(daily),
        "daily_source_totals": daily,
        "duplicate_source_symbol_dates": duplicates,
        "cross_source_comparison_count": len(cross_source),
        "cross_source_comparisons": cross_source,
        "control_total_results": control_results,
        "field_semantics": {
            "volume": "shares traded; never substitute for turnover",
            "turnover_npr": "value traded in Nepalese rupees; absent values remain null",
        },
        "promotion_allowed": False,
        "policy": "source_specific_totals_and_row_comparisons_no_auto_repair_or_source_selection",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", action="append", required=True,
                        help="CSV path, or source_id=CSV path when the file has no source_id column")
    parser.add_argument("--control-totals", type=Path)
    parser.add_argument("--output", type=Path, default=Path("data/reports/ohlcv-source-daily-reconciliation.json"))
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
    report = reconcile_ohlcv_sources(paths, args.control_totals, source_ids)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "source_date_count": report["source_date_count"],
        "duplicate_source_symbol_date_count": len(report["duplicate_source_symbol_dates"]),
        "cross_source_comparison_count": report["cross_source_comparison_count"],
        "cross_source_conflict_count": sum(x["classification"] == "cross_source_conflict" for x in report["cross_source_comparisons"]),
        "exact_hclv_match_count": sum(x["hclv_exact"] for x in report["cross_source_comparisons"]),
        "exact_ohlcv_match_count": sum(x["ohlcv_exact"] for x in report["cross_source_comparisons"]),
        "control_total_failure_count": sum(x["status"] == "failed" for x in report["control_total_results"]),
        "promotion_allowed": report["promotion_allowed"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

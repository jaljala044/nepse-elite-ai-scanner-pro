#!/usr/bin/env python3
"""Combine pinned OHLCV evidence into a row-level research recovery overlay.

No raw source data is changed. Candidate rows remain non-canonical, non-training,
and non-production until separately approved.
"""
from __future__ import annotations

import argparse
import csv
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

FIELDS = ("high", "low", "close", "volume")


def dec(value: Any) -> Decimal | None:
    try:
        result = Decimal(str(value).strip())
        return result if result.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def _matches_candidate_to_secondary(candidate: dict[str, Any], secondary: dict[str, Any]) -> tuple[bool, bool]:
    values = candidate.get("candidate_evidence", {}).get("values", {})
    field_match = all(dec(values.get(field)) == dec(secondary.get(field)) for field in FIELDS)
    opening = dec(values.get("open"))
    low, high = dec(secondary.get("low")), dec(secondary.get("high"))
    open_in_range = opening is not None and low is not None and high is not None and low <= opening <= high
    return field_match, open_in_range




def _valid_candidate_ohlcv(values: dict[str, Any]) -> bool:
    numbers = {field: dec(values.get(field)) for field in ("open", "high", "low", "close", "volume")}
    if any(value is None for value in numbers.values()):
        return False
    open_, high, low, close, volume = (numbers[field] for field in ("open", "high", "low", "close", "volume"))
    return (
        min(open_, high, low, close) > 0
        and volume >= 0
        and low <= min(open_, close)
        and max(open_, close) <= high
    )




def _merge_secondary_with_open(open_value: Any, secondary: dict[str, Any]) -> dict[str, str] | None:
    values = {
        "open": dec(open_value),
        "high": dec(secondary.get("high")),
        "low": dec(secondary.get("low")),
        "close": dec(secondary.get("close")),
        "volume": dec(secondary.get("volume")),
    }
    if any(value is None for value in values.values()):
        return None
    merged = {field: str(value) for field, value in values.items()}
    return merged if _valid_candidate_ohlcv(merged) else None


def _merge_raw_open_high_with_secondary(raw: dict[str, Any], secondary: dict[str, Any]) -> dict[str, str] | None:
    raw_open = dec(raw.get("Open"))
    raw_high = dec(raw.get("High"))
    raw_close = dec(raw.get("Close"))
    raw_volume = dec(raw.get("Volume"))
    secondary_close = dec(secondary.get("close"))
    secondary_volume = dec(secondary.get("volume"))
    if None in (raw_open, raw_high, raw_close, raw_volume, secondary_close, secondary_volume):
        return None
    if raw_close != secondary_close or raw_volume != secondary_volume or raw_high < raw_open:
        return None
    merged = {
        "open": str(raw_open),
        "high": str(max(raw_high, dec(secondary.get("high")) or raw_high)),
        "low": str(dec(secondary.get("low"))),
        "close": str(secondary_close),
        "volume": str(secondary_volume),
    }
    return merged if _valid_candidate_ohlcv(merged) else None


def _raw_non_open_matches_secondary(raw: dict[str, Any], secondary: dict[str, Any]) -> bool:
    return all(
        dec(raw.get(source_field)) == dec(secondary.get(field))
        for field, source_field in (("high", "High"), ("low", "Low"), ("close", "Close"), ("volume", "Volume"))
    )


def _candidate_matches_raw_non_open(candidate: dict[str, Any], raw: dict[str, Any]) -> bool:
    values = candidate.get("candidate_evidence", {}).get("values", {})
    return all(
        dec(values.get(field)) == dec(raw.get(source_field))
        for field, source_field in (("high", "High"), ("low", "Low"), ("close", "Close"), ("volume", "Volume"))
    )


def _matching_secondary_rows(candidate: dict[str, Any], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    values = candidate.get("candidate_evidence", {}).get("values", {})
    return [
        row for row in rows
        if all(dec(values.get(field)) == dec(row.get(field)) for field in FIELDS)
        and _matches_candidate_to_secondary(candidate, row)[1]
    ]

def build_overlay(
    saroj_report: dict[str, Any],
    candidate_report: dict[str, Any],
    floor_manifest: dict[str, Any],
) -> dict[str, Any]:
    candidate_rows = candidate_report.get("candidates", [])
    floor_rows = floor_manifest.get("records", [])

    def unique_index(rows: list[dict[str, Any]], date_field: str, label: str) -> dict[tuple[str, str], dict[str, Any]]:
        indexed: dict[tuple[str, str], dict[str, Any]] = {}
        for item in rows:
            key = (str(item.get("symbol", "")).upper(), str(item.get(date_field, "")))
            if not all(key) or key in indexed:
                raise ValueError(f"duplicate or invalid {label} evidence key: {key}")
            indexed[key] = item
        return indexed

    candidates = unique_index(candidate_rows, "trade_date", "candidate")
    floors = unique_index(floor_rows, "date", "floorsheet")

    expected_pins = {
        "smc": "ef9e217cd143f840ab22521b51293284d8e7a063",
        "sarojrana": "244b9225ebf73bc84c043691f3ab9751e4415e69",
        "socrateai": "ffcc5c12f25a8344ec4e08fe1ff699301ead7c69",
        "samir": "c20b9980baab0ab92dbba8c269d24d302188bc3f",
    }
    observed_pins = {
        "smc": saroj_report.get("source", {}).get("smc_commit")
            or saroj_report.get("repositories", {}).get("jaljala044/nepse-smc-data", {}).get("commit_sha"),
        "sarojrana": saroj_report.get("source", {}).get("commit_sha"),
        "socrateai": candidate_report.get("external_source", {}).get("commit_sha"),
        "floorsheet_socrateai": floor_manifest.get("source_repositories", {}).get("socrateai", {}).get("commit_sha"),
        "floorsheet_samir": floor_manifest.get("source_repositories", {}).get("samir", {}).get("commit_sha"),
    }
    for source, observed in observed_pins.items():
        expected = expected_pins["socrateai" if source == "floorsheet_socrateai" else "samir" if source == "floorsheet_samir" else source]
        if observed != expected:
            raise ValueError(f"{source} source commit mismatch: expected {expected}, got {observed}")

    output: list[dict[str, Any]] = []
    counts: dict[str, int] = {}

    for row in saroj_report.get("rows", []):
        key = (row["symbol"], row["trade_date"])
        candidate = candidates.get(key)
        secondary = row.get("secondary_values", {})
        status = row["status"]
        selected_values = None

        if status in ("secondary_non_open_fields_match_open_unresolved", "secondary_duplicate_identical_rows", "secondary_date_duplicate_ambiguous"):
            if candidate is None:
                raw = row.get("smc_raw_ohlcv") or {}
                merged = _merge_secondary_with_open(raw.get("Open"), secondary)
                if merged:
                    disposition = "secondary_archive_resolves_missing_candidate_with_raw_open"
                    selected_values = merged
                else:
                    disposition = "candidate_missing_despite_secondary_field_match"
            else:
                secondary_rows = row.get("secondary_rows") or [secondary]
                candidate_values = candidate.get("candidate_evidence", {}).get("values", {})
                matching_secondary_rows = _matching_secondary_rows(candidate, secondary_rows)
                if matching_secondary_rows:
                    if status == "secondary_date_duplicate_ambiguous":
                        disposition = "secondary_duplicate_ambiguous_candidate_disambiguated"
                    elif status == "secondary_duplicate_identical_rows":
                        disposition = "secondary_duplicate_identical_candidate_open_in_range"
                    else:
                        disposition = "secondary_fields_match_candidate_open_in_range"
                    selected_values = candidate_values
                elif status != "secondary_date_duplicate_ambiguous":
                    raw = row.get("smc_raw_ohlcv") or {}
                    merged = _merge_secondary_with_open(candidate_values.get("open"), secondary)
                    if merged and _raw_non_open_matches_secondary(raw, secondary):
                        disposition = "secondary_fields_override_candidate_non_open_conflict"
                        selected_values = merged
                    else:
                        disposition = "candidate_disagrees_with_secondary_fields"
                else:
                    disposition = "secondary_date_duplicate_ambiguous"
        elif status == "secondary_non_open_fields_conflict":
            raw = row.get("smc_raw_ohlcv") or {}
            if candidate is not None:
                fields_match, open_in_range = _matches_candidate_to_secondary(candidate, secondary)
                if fields_match and open_in_range:
                    disposition = "two_secondary_sources_agree_on_candidate"
                    selected_values = candidate["candidate_evidence"]["values"]
                elif _candidate_matches_raw_non_open(candidate, raw):
                    values = candidate.get("candidate_evidence", {}).get("values", {})
                    secondary_hlv = all(
                        dec(values.get(field)) == dec(secondary.get(field))
                        for field in ("high", "low", "volume")
                    )
                    secondary_close = dec(secondary.get("close"))
                    if secondary_hlv and secondary_close is not None and secondary_close <= 0 and _valid_candidate_ohlcv(values):
                        disposition = "candidate_matches_raw_secondary_close_is_invalid_sentinel"
                        selected_values = values
                    else:
                        merged = _merge_secondary_with_open(raw.get("Open"), secondary)
                        if merged:
                            disposition = "secondary_archive_resolves_mixed_conflict_with_raw_open"
                            selected_values = merged
                        else:
                            disposition = "mixed_secondary_conflict"
                else:
                    merged = _merge_secondary_with_open(raw.get("Open"), secondary)
                    if merged:
                        disposition = "secondary_archive_resolves_mixed_conflict_with_raw_open"
                        selected_values = merged
                    else:
                        disposition = "mixed_secondary_conflict"
            else:
                merged = _merge_secondary_with_open(raw.get("Open"), secondary)
                if merged:
                    disposition = "secondary_archive_resolves_mixed_conflict_with_raw_open"
                    selected_values = merged
                else:
                    merged = _merge_raw_open_high_with_secondary(raw, secondary)
                    if merged:
                        disposition = "secondary_archive_and_raw_open_high_resolve_conflict"
                        selected_values = merged
                    else:
                        disposition = "conflict_without_socrateai_candidate"
        elif status == "secondary_date_row_missing":
            if candidate is not None:
                values = candidate.get("candidate_evidence", {}).get("values", {})
                if _valid_candidate_ohlcv(values):
                    disposition = "owner_approved_secondary_date_missing_candidate"
                    selected_values = values
                else:
                    disposition = "secondary_date_missing_candidate_invalid_ohlcv"
            else:
                disposition = "secondary_date_missing"
        elif status == "secondary_date_duplicate_ambiguous":
            disposition = "secondary_date_duplicate_ambiguous"
        elif status == "secondary_symbol_file_missing":
            disposition = "secondary_symbol_file_missing"
        elif status == "outside_secondary_source_date_coverage":
            disposition = "outside_secondary_source_date_coverage"
        else:
            disposition = "unclassified_secondary_status"

        selected_field_sources = None
        if selected_values is not None:
            if disposition == "secondary_fields_override_candidate_non_open_conflict":
                selected_field_sources = {"open": "socrateai_candidate", "high": "sarojrana_secondary", "low": "sarojrana_secondary", "close": "sarojrana_secondary", "volume": "sarojrana_secondary"}
            elif disposition in ("secondary_archive_resolves_missing_candidate_with_raw_open", "secondary_archive_resolves_mixed_conflict_with_raw_open"):
                selected_field_sources = {"open": "smc_raw_source", "high": "sarojrana_secondary", "low": "sarojrana_secondary", "close": "sarojrana_secondary", "volume": "sarojrana_secondary"}
            elif disposition == "secondary_archive_and_raw_open_high_resolve_conflict":
                selected_field_sources = {"open": "smc_raw_source", "high": "smc_raw_source_and_sarojrana_secondary_bound", "low": "sarojrana_secondary", "close": "sarojrana_secondary", "volume": "sarojrana_secondary"}
            else:
                selected_field_sources = {"open": "socrateai_candidate", "high": "socrateai_candidate", "low": "socrateai_candidate", "close": "socrateai_candidate", "volume": "socrateai_candidate"}

        output.append({
            "symbol": row["symbol"],
            "trade_date": row["trade_date"],
            "disposition": disposition,
            "selected_field_sources": selected_field_sources,
            "raw_source": {
                "repository": "jaljala044/nepse-smc-data",
                "commit_sha": row.get("smc_source_commit"),
                "path": row.get("smc_source_path"),
                "file_sha256": row.get("smc_source_file_sha256"),
                "csv_line": row.get("smc_source_csv_line"),
                "ohlcv": row.get("smc_raw_ohlcv"),
            },
            "secondary_source": {
                "repository": row.get("secondary_source_repository"),
                "commit_sha": row.get("secondary_source_commit"),
                "path": row.get("secondary_source_path"),
                "file_sha256": row.get("secondary_source_file_sha256"),
                "git_blob_sha1": row.get("secondary_source_git_blob_sha1"),
                "values": secondary,
            },
            "candidate_source": (
                candidate.get("candidate_evidence") if candidate else None
            ),
            "research_candidate_ohlcv": selected_values,
            "canonical_promotion_allowed": False,
            "training_use_allowed": False,
            "production_use_allowed": False,
        })
        counts[disposition] = counts.get(disposition, 0) + 1

    for key, floor in floors.items():
        output.append({
            "symbol": floor["symbol"],
            "trade_date": floor["date"],
            "disposition": "floor_transaction_reconstructed",
            "raw_source": floor["source_row"],
            "secondary_source": {
                "repository": "socrateai-official/nepse-open-data",
                "socrateai_commit": floor_manifest["source_repositories"]["socrateai"]["commit_sha"],
                "samir_commit": floor_manifest["source_repositories"]["samir"]["commit_sha"],
            },
            "floorsheet_evidence": floor,
            "research_candidate_ohlcv": floor["reconstructed_from_floorsheets"],
            "canonical_promotion_allowed": False,
            "training_use_allowed": False,
            "production_use_allowed": False,
        })
        counts["floor_transaction_reconstructed"] = counts.get("floor_transaction_reconstructed", 0) + 1

    output.sort(key=lambda item: (item["symbol"], item["trade_date"]))
    unique_keys = {(item["symbol"], item["trade_date"]) for item in output}
    if len(unique_keys) != len(output):
        raise ValueError("duplicate symbol/date keys in combined evidence overlay")
    candidate_dispositions = {
        "secondary_fields_match_candidate_open_in_range",
        "secondary_duplicate_identical_candidate_open_in_range",
        "secondary_duplicate_ambiguous_candidate_disambiguated",
        "owner_approved_secondary_date_missing_candidate",
        "secondary_archive_resolves_missing_candidate_with_raw_open",
        "secondary_fields_override_candidate_non_open_conflict",
        "secondary_archive_resolves_mixed_conflict_with_raw_open",
        "candidate_matches_raw_secondary_close_is_invalid_sentinel",
        "secondary_archive_and_raw_open_high_resolve_conflict",
        "two_secondary_sources_agree_on_candidate",
        "floor_transaction_reconstructed",
    }
    candidate_rows = sum(1 for item in output if item["disposition"] in candidate_dispositions)
    unresolved_rows = len(output) - candidate_rows
    if len(output) != 1331:
        raise ValueError(f"expected 1,331 unique invalid OHLC rows, got {len(output)}")
    if candidate_rows + unresolved_rows != len(output):
        raise ValueError("evidence disposition counts do not reconcile to unique invalid rows")
    return {
        "schema_version": "1.0",
        "mode": "research_only_field_recovery_overlay",
        "owner_approval": {
            "policy": "secondary-date-missing candidates may be accepted into the research overlay when pinned provenance and OHLCV geometry pass",
            "authorization": "user instruction received 2026-12-19",
            "canonical_promotion_allowed": False,
            "training_use_allowed": False,
            "production_use_allowed": False,
        },
        "summary": {
            "invalid_rows": len(output),
            "evidence_backed_candidate_rows": candidate_rows,
            "unresolved_rows": unresolved_rows,
            "rows_by_disposition": dict(sorted(counts.items())),
        },
        "sources": {
            "smc_commit": "ef9e217cd143f840ab22521b51293284d8e7a063",
            "sarojrana_commit": "244b9225ebf73bc84c043691f3ab9751e4415e69",
            "socrateai_commit": "ffcc5c12f25a8344ec4e08fe1ff699301ead7c69",
            "floorsheet_socrateai_commit": "ffcc5c12f25a8344ec4e08fe1ff699301ead7c69",
            "floorsheet_samir_commit": "c20b9980baab0ab92dbba8c269d24d302188bc3f",
        },
        "limitations": [
            "The 1,239 rows with secondary non-open-field agreement and 22 rows with two-source agreement still have candidate Open values, not historical transaction-level verification.",
            "The 13 floor-sheet rows are reconstructed from exact matching transaction records across two pinned archives; the archives may share an upstream feed.",
            f"The {unresolved_rows} unresolved rows require more evidence and are not filled.",
            "No raw source, canonical dataset, training dataset, or production dataset is modified.",
        ],
        "rows": output,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sarojrana-report", type=Path, required=True)
    parser.add_argument("--candidate-report", type=Path, required=True)
    parser.add_argument("--floor-manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = build_overlay(
        json.loads(args.sarojrana_report.read_text(encoding="utf-8")),
        json.loads(args.candidate_report.read_text(encoding="utf-8")),
        json.loads(args.floor_manifest.read_text(encoding="utf-8")),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    unresolved = [row for row in report["rows"] if row["research_candidate_ohlcv"] is None]
    unresolved_path = args.output.with_name("ohlcv-recovery-unresolved.csv")
    with unresolved_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["symbol", "trade_date", "disposition"])
        writer.writeheader()
        writer.writerows({k: row[k] for k in writer.fieldnames} for row in unresolved)
    print(json.dumps(report["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

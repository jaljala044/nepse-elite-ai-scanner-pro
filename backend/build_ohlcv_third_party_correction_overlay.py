#!/usr/bin/env python3
"""Build a non-canonical OHLCV correction-candidate overlay from MIT-licensed SocrateAI EOD.

The overlay is a reproducible research aid. It never edits source archives, resolves
an exception, admits canonical data, enables training, or authorizes production use.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

FIELDS = ("open", "high", "low", "close", "volume")
EXPECTED_EXTERNAL_REPO = "socrateai-official/nepse-open-data"


def number(value: Any) -> Decimal | None:
    try:
        result = Decimal(str(value).strip())
        return result if result.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def normalized_row(row: dict[str, Any]) -> dict[str, Decimal | None]:
    lower = {str(key).strip().lower(): value for key, value in row.items()}
    return {field: number(lower.get(field)) for field in FIELDS}


def valid_ohlcv(row: dict[str, Any]) -> bool:
    values = normalized_row(row)
    if any(values[field] is None for field in FIELDS):
        return False
    open_, high, low, close, volume = (values[field] for field in FIELDS)
    assert open_ is not None and high is not None and low is not None
    assert close is not None and volume is not None
    return (
        min(open_, high, low, close) > 0
        and volume >= 0
        and volume == volume.to_integral_value()
        and low <= min(open_, close)
        and max(open_, close) <= high
    )


def difference_fields(left: dict[str, Any], right: dict[str, Any]) -> list[str]:
    a, b = normalized_row(left), normalized_row(right)
    return [field for field in FIELDS if a[field] is None or b[field] is None or a[field] != b[field]]


def _source_matches_ledger(crosscheck_row: dict[str, Any], ledger_record: dict[str, Any]) -> bool:
    source_rows = crosscheck_row.get("source_rows", {})
    source = source_rows.get(ledger_record.get("source_repository"))
    raw = ledger_record.get("raw_source_row")
    return isinstance(source, dict) and isinstance(raw, dict) and not difference_fields(source, raw)


def build_overlay(ledger: dict[str, Any], external_report: dict[str, Any]) -> dict[str, Any]:
    external_repo = external_report.get("external_source")
    external_commit = str(external_report.get("external_commit_sha") or "")
    license_text = str(external_report.get("license") or "")
    if external_repo != EXPECTED_EXTERNAL_REPO:
        raise ValueError(f"unexpected external source: {external_repo!r}")
    if not re.fullmatch(r"[0-9a-f]{40}", external_commit):
        raise ValueError("external report must contain a pinned 40-character commit SHA")
    if "MIT" not in license_text:
        raise ValueError("external source license must retain the MIT attribution")
    ledger_repositories = ledger.get("source_audit", {}).get("repositories", {})
    external_lookup: dict[tuple[str, str], dict[str, Any]] = {}
    duplicate_external_rows: dict[tuple[str, str], list[dict[str, Any]]] = {}
    ambiguous_external_keys: set[tuple[str, str]] = set()
    for external_item in external_report.get("records", []):
        key = (
            str(external_item.get("symbol", "")).upper(),
            str(external_item.get("date", "")),
        )
        if key in duplicate_external_rows:
            duplicate_external_rows[key].append(external_item)
        elif key in external_lookup:
            ambiguous_external_keys.add(key)
            duplicate_external_rows[key] = [external_lookup.pop(key), external_item]
        else:
            external_lookup[key] = external_item

    # The producer may represent multiple raw CSV rows in one ambiguity
    # record rather than emit repeated report records.
    for key, record in list(external_lookup.items()):
        if record.get("external_status") == "duplicate_symbol_rows":
            ambiguous_external_keys.add(key)
            duplicate_external_rows[key] = [external_lookup.pop(key)]
    for key, reports in duplicate_external_rows.items():
        evidence = []
        for report in reports:
            embedded = report.get("duplicate_external_rows")
            if (report.get("external_status") == "duplicate_symbol_rows"
                    and isinstance(embedded, list) and embedded):
                # Keep the raw rows and their report-level source provenance.
                evidence.extend({**report, "duplicate_external_rows": None,
                                 "external_row": row} for row in embedded)
            else:
                evidence.append(report)
        duplicate_external_rows[key] = evidence

    candidates: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    statuses: Counter[str] = Counter()
    invalid_records = [
        item for item in ledger.get("exceptions", [])
        if item.get("exception_type") == "invalid_ohlc"
    ]

    for item in invalid_records:
        symbol = str(item.get("symbol", "")).upper()
        day = str(item.get("trade_date", ""))
        key = (symbol, day)
        external = external_lookup.get(key)
        reason = ""
        source_commit_pin = item.get("source_commit_sha")
        source_file_pin = item.get("source_file_sha256")
        if key in ambiguous_external_keys:
            reason = "external_crosscheck_duplicate_symbol_date_ambiguous"
        elif (not isinstance(source_commit_pin, str)
                or not re.fullmatch(r"[0-9a-f]{40}", source_commit_pin)
                or not isinstance(source_file_pin, str)
                or not re.fullmatch(r"[0-9a-f]{64}", source_file_pin)):
            reason = "source_commit_or_file_hash_pin_missing_or_invalid"
        elif external is None:
            reason = "external_crosscheck_record_missing"
        elif external.get("external_status") != "matched_symbol" or not isinstance(external.get("external_row"), dict):
            reason = str(external.get("classification") or external.get("external_status") or "external_row_unavailable")
        elif not _source_matches_ledger(external, item):
            reason = "crosscheck_source_row_does_not_match_pinned_ledger_row"
        else:
            source_snapshot = ledger_repositories.get(item.get("source_repository"), {})
            if source_snapshot.get("commit_sha") != item.get("source_commit_sha"):
                reason = "ledger_source_commit_mismatch"
            else:
                external_row = external["external_row"]
                if not valid_ohlcv(external_row):
                    reason = "external_candidate_fails_ohlcv_geometry"
                elif not difference_fields(item.get("raw_source_row", {}), external_row):
                    reason = "external_row_repeats_invalid_source_values"
                elif not re.fullmatch(r"[0-9a-f]{64}", str(external.get("external_file_sha256") or "")):
                    reason = "external_daily_file_sha256_missing_or_invalid"

        if reason:
            statuses[reason] += 1
            unresolved.append({
                "exception_id": item.get("exception_id"),
                "symbol": symbol,
                "trade_date": day,
                "reason": reason,
                "source_repository": item.get("source_repository"),
                "source_commit_sha": item.get("source_commit_sha"),
                "source_path": item.get("source_path"),
                "source_file_sha256": item.get("source_file_sha256"),
                "source_csv_line": item.get("source_csv_line"),
                "external_duplicate_rows": duplicate_external_rows.get(key, []),
                "external_duplicate_row_count": len(duplicate_external_rows.get(key, [])),
            })
            continue

        external_row = external["external_row"]
        changed_fields = difference_fields(item.get("raw_source_row", {}), external_row)
        source_commit = str(item.get("source_commit_sha"))
        source_repo = str(item.get("source_repository"))
        source_path = str(item.get("source_path"))
        candidates.append({
            "exception_id": item.get("exception_id"),
            "symbol": symbol,
            "trade_date": day,
            "candidate_status": "third_party_research_candidate",
            "source_evidence": {
                "repository": source_repo,
                "commit_sha": source_commit,
                "path": source_path,
                "file_sha256": item.get("source_file_sha256"),
                "csv_line": item.get("source_csv_line"),
                "raw_row": item.get("raw_source_row"),
            },
            "candidate_evidence": {
                "repository": external_repo,
                "commit_sha": external_commit,
                "path": f"ohlc_unadjusted_stock/unadj_{day}.csv",
                "file_sha256": external["external_file_sha256"],
                "url": (
                    f"https://github.com/{external_repo}/blob/{external_commit}/"
                    f"ohlc_unadjusted_stock/unadj_{day}.csv"
                ),
                "license": license_text,
                "values": {field: str(number(external_row[field])) for field in FIELDS},
            },
            "changed_fields": changed_fields,
            "raw_source_rows_modified": False,
            "canonical_promotion_allowed": False,
            "training_use_allowed": False,
            "production_use_allowed": False,
        })
        statuses["third_party_research_candidate"] += 1

    candidates.sort(key=lambda row: (row["symbol"], row["trade_date"], row["exception_id"]))
    unresolved.sort(key=lambda row: (row["symbol"], row["trade_date"], row["exception_id"] or ""))
    return {
        "schema_version": "1.0",
        "mode": "third_party_research_overlay_no_source_mutation_no_canonical_promotion",
        "external_source": {
            "repository": external_repo,
            "commit_sha": external_commit,
            "license": license_text,
        },
        "source_ledger_canonical_json_sha256": hashlib.sha256(
            json.dumps(ledger, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest(),
        "counts": {
            "invalid_source_rows": len(invalid_records),
            "candidate_rows": len(candidates),
            "unresolved_rows": len(unresolved),
            "external_duplicate_symbol_dates": len(ambiguous_external_keys),
            "external_duplicate_rows": sum(len(rows) for rows in duplicate_external_rows.values()),
            "candidate_status_counts": dict(sorted(statuses.items())),
        },
        "candidates": candidates,
        "unresolved": unresolved,
        "limitations": [
            "SocrateAI is a third-party dataset, not an exchange-origin record.",
            "Candidate values are not declared correct solely because their OHLC geometry is valid.",
            "The original source rows remain unchanged and remain quarantined in the canonical ledger.",
            "This overlay is research-only; canonical admission, training and production use remain disabled.",
        ],
    }


def write_overlay(ledger_path: Path, external_path: Path, json_path: Path, csv_path: Path) -> dict[str, Any]:
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    external = json.loads(external_path.read_text(encoding="utf-8"))
    overlay = build_overlay(ledger, external)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "exception_id", "symbol", "trade_date", "candidate_status",
        "source_repository", "source_commit_sha", "source_path", "source_file_sha256",
        "source_csv_line", "candidate_repository", "candidate_commit_sha",
        "candidate_path", "candidate_file_sha256", "open", "high", "low", "close",
        "volume", "changed_fields", "canonical_promotion_allowed",
        "training_use_allowed", "production_use_allowed",
    ]
    if json_path.resolve() == csv_path.resolve():
        raise ValueError("overlay JSON and CSV output paths must differ")
    if json_path.resolve() in {ledger_path.resolve(), external_path.resolve()} or csv_path.resolve() in {ledger_path.resolve(), external_path.resolve()}:
        raise ValueError("overlay outputs must not replace evidence inputs")
    # A previous JSON receipt cannot remain visible while its CSV is replaced.
    json_path.unlink(missing_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in overlay["candidates"]:
            source, candidate = row["source_evidence"], row["candidate_evidence"]
            values = candidate["values"]
            writer.writerow({
                "exception_id": row["exception_id"], "symbol": row["symbol"],
                "trade_date": row["trade_date"], "candidate_status": row["candidate_status"],
                "source_repository": source["repository"], "source_commit_sha": source["commit_sha"],
                "source_path": source["path"], "source_file_sha256": source["file_sha256"],
                "source_csv_line": source["csv_line"], "candidate_repository": candidate["repository"],
                "candidate_commit_sha": candidate["commit_sha"], "candidate_path": candidate["path"],
                "candidate_file_sha256": candidate["file_sha256"], **values,
                "changed_fields": "|".join(row["changed_fields"]),
                "canonical_promotion_allowed": "false", "training_use_allowed": "false",
                "production_use_allowed": "false",
            })
    # Publish the JSON sidecar only after the CSV is fully written.
    json_path.write_text(json.dumps(overlay, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return overlay


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--external-report", type=Path, required=True)
    parser.add_argument("--json-output", type=Path, required=True)
    parser.add_argument("--csv-output", type=Path, required=True)
    args = parser.parse_args()
    result = write_overlay(args.ledger, args.external_report, args.json_output, args.csv_output)
    print(json.dumps({
        "output_json": str(args.json_output),
        "output_csv": str(args.csv_output),
        **result["counts"],
        "canonical_promotion_allowed": False,
        "training_use_allowed": False,
        "production_use_allowed": False,
    }, indent=2))


if __name__ == "__main__":
    main()

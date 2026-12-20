#!/usr/bin/env python3
"""Validate the row-level OHLCV recovery overlay without promoting source data."""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

SMC_COMMIT = "ef9e217cd143f840ab22521b51293284d8e7a063"
SOCRATEAI_COMMIT = "ffcc5c12f25a8344ec4e08fe1ff699301ead7c69"
SAROJRANA_COMMIT = "244b9225ebf73bc84c043691f3ab9751e4415e69"
HISTORY_COMMIT = "c87b9d774fdd3ee46c3e96af9b72c810347ef47f"
SHA256 = re.compile(r"^[0-9a-f]{64}$")
GIT_SHA1 = re.compile(r"^[0-9a-f]{40}$")
EXPECTED_DISPOSITIONS = {
    "candidate_matches_raw_secondary_close_is_invalid_sentinel": 1,
    "floor_transaction_reconstructed": 23,
    "non_trading_session_excluded": 1,
    "secondary_date_missing_candidate_quarantined": 36,
    "secondary_archive_and_raw_open_high_resolve_conflict": 1,
    "secondary_archive_resolves_mixed_conflict_with_raw_open": 3,
    "secondary_duplicate_identical_candidate_open_in_range": 1,
    "secondary_fields_match_candidate_open_in_range": 1239,
    "secondary_fields_override_candidate_non_open_conflict": 4,
    "two_secondary_sources_agree_on_candidate": 22,
}
MISSING_SECONDARY_DATE = "secondary_date_missing_candidate_quarantined"
NON_TRADING = "non_trading_session_excluded"
FLOOR = "floor_transaction_reconstructed"


def _decimal(value: Any, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"invalid {field}: {value!r}") from exc
    if not result.is_finite():
        raise ValueError(f"non-finite {field}: {value!r}")
    return result


def _valid_ohlcv(values: Any) -> bool:
    if not isinstance(values, dict):
        return False
    try:
        opening = _decimal(values["open"], "open")
        high = _decimal(values["high"], "high")
        low = _decimal(values["low"], "low")
        close = _decimal(values["close"], "close")
        volume = _decimal(values["volume"], "volume")
    except (KeyError, ValueError):
        return False
    return (
        min(opening, high, low, close) > 0
        and volume >= 0
        and low <= min(opening, close)
        and max(opening, close) <= high
    )


def validate_overlay(
    report: dict[str, Any],
    *,
    expected_rows: int = 1331,
    expected_dispositions: dict[str, int] | None = None,
) -> dict[str, Any]:
    expected = EXPECTED_DISPOSITIONS if expected_dispositions is None else expected_dispositions
    errors: list[str] = []
    rows = report.get("rows")
    if not isinstance(rows, list):
        raise ValueError("overlay rows must be a list")
    counts = Counter(str(row.get("disposition", "")) for row in rows)
    summary = report.get("summary", {})
    if len(rows) != expected_rows:
        errors.append(f"row count {len(rows)} != expected {expected_rows}")
    if dict(counts) != dict(expected):
        errors.append(f"disposition counts differ: actual={dict(counts)} expected={dict(expected)}")
    if summary.get("rows_by_disposition") != dict(expected):
        errors.append("summary disposition counts do not match the required row-level counts")
    if summary.get("invalid_rows") != expected_rows:
        errors.append("summary invalid_rows does not match the row inventory")
    expected_non_trading = expected.get(NON_TRADING, 0)
    expected_unresolved = expected.get(MISSING_SECONDARY_DATE, 0)
    if summary.get("evidence_backed_candidate_rows") != expected_rows - expected_non_trading - expected_unresolved:
        errors.append("research candidate count does not reconcile to the row inventory")
    if summary.get("unresolved_rows") != expected_unresolved:
        errors.append("unresolved rows do not reconcile to the quarantined missing-date inventory")
    if summary.get("non_trading_session_exclusions") != expected_non_trading:
        errors.append("non-trading exclusion count does not reconcile")
    seen_source_rows: set[tuple[str, str, int]] = set()
    for index, row in enumerate(rows):
        label = f"row[{index}] {row.get('symbol')} {row.get('trade_date')}"
        raw = row.get("raw_source")
        if not isinstance(raw, dict):
            errors.append(f"{label}: raw source locator is missing")
            continue
        if raw.get("repository") != "jaljala044/nepse-smc-data" or raw.get("commit_sha") != SMC_COMMIT:
            errors.append(f"{label}: raw source repository/commit pin mismatch")
        if not raw.get("path") or not SHA256.fullmatch(str(raw.get("file_sha256", ""))):
            errors.append(f"{label}: raw source path or SHA-256 is missing")
        line = raw.get("csv_line")
        if not isinstance(line, int) or line < 2:
            errors.append(f"{label}: raw source CSV line is invalid")
        else:
            identity = (str(raw.get("repository")), str(raw.get("path")), line)
            if identity in seen_source_rows:
                errors.append(f"{label}: duplicate raw source row locator")
            seen_source_rows.add(identity)
        raw_values = raw.get("ohlcv") or raw.get("raw_ohlcv") or {}
        raw_date = raw_values.get("Date")
        if raw_date is not None:
            if raw_date != row.get("trade_date"):
                errors.append(f"{label}: raw source date does not match overlay date")
        elif row.get("disposition") == FLOOR:
            floor_date = row.get("floorsheet_evidence", {}).get("date")
            if floor_date != row.get("trade_date"):
                errors.append(f"{label}: date-less raw floorsheet row lacks a matching floorsheet evidence date")
        else:
            errors.append(f"{label}: raw source date is absent without an audited date field")

        for gate in ("canonical_promotion_allowed", "training_use_allowed", "production_use_allowed"):
            if row.get(gate) is not False:
                errors.append(f"{label}: {gate} must remain false")

        disposition = row.get("disposition")
        if disposition == NON_TRADING:
            evidence = row.get("non_trading_session_evidence", {})
            history = evidence.get("history_source", {})
            try:
                is_saturday = date.fromisoformat(str(row.get("trade_date"))).weekday() == 5
            except ValueError:
                is_saturday = False
            if not is_saturday or evidence.get("status") != "no_trading_session_evidenced":
                errors.append(f"{label}: non-trading disposition lacks Saturday evidence")
            if history.get("repository") != "rajeevpaudel/nepse-history" or history.get("commit_sha") != HISTORY_COMMIT:
                errors.append(f"{label}: non-trading historical source pin mismatch")
            for key in ("floorsheet_git_blob_sha", "daily_ohlcv_git_blob_sha"):
                if not GIT_SHA1.fullmatch(str(history.get(key, ""))):
                    errors.append(f"{label}: non-trading {key} is invalid")
            if history.get("floorsheet_transaction_count") != 0 or history.get("daily_ohlcv_record_count") != 0:
                errors.append(f"{label}: non-trading source files are not both empty")
            if row.get("research_candidate_ohlcv") is not None or row.get("floorsheet_evidence") is not None:
                errors.append(f"{label}: non-trading row must not carry a candidate candle")
            continue

        if disposition == FLOOR:
            floor = row.get("floorsheet_evidence", {})
            values = floor.get("reconstructed_from_floorsheets")
            verification = floor.get("verification", {})
            if floor.get("symbol") != row.get("symbol") or floor.get("date") != row.get("trade_date"):
                errors.append(f"{label}: floorsheet evidence identity mismatch")
            if not _valid_ohlcv(values):
                errors.append(f"{label}: reconstructed floorsheet OHLCV geometry is invalid")
            if verification.get("duplicate_transaction_ids") != 0:
                if verification.get("exact_contract_id_match") is not True or verification.get("missing_contract_ids") != 0 or verification.get("extra_contract_ids") != 0 or verification.get("field_mismatches") != 0:
                    errors.append(f"{label}: dual-archive transaction parity is incomplete")
            if verification.get("matched_trade_count", 0) <= 0:
                errors.append(f"{label}: floorsheet transaction count is missing")
            if verification.get("volume_sum", values.get("volume") if isinstance(values, dict) else None) != values.get("volume") if isinstance(values, dict) else True:
                errors.append(f"{label}: floorsheet volume does not reconcile")
            source_commit = verification.get("source_commit_sha")
            source_blob = verification.get("source_git_blob_sha")
            if source_commit is not None:
                if source_commit != HISTORY_COMMIT or not GIT_SHA1.fullmatch(str(source_blob or "")):
                    errors.append(f"{label}: historical floorsheet source pin/hash is invalid")
            continue

        values = row.get("research_candidate_ohlcv")
        candidate = row.get("candidate_source")
        candidate_optional = disposition == "secondary_archive_and_raw_open_high_resolve_conflict"
        if not isinstance(candidate, dict):
            if not candidate_optional:
                errors.append(f"{label}: candidate source repository is missing")
        else:
            if candidate.get("repository") != "socrateai-official/nepse-open-data":
                errors.append(f"{label}: candidate source repository is invalid")
            if candidate.get("commit_sha") != SOCRATEAI_COMMIT:
                errors.append(f"{label}: candidate source commit pin mismatch")
            if not candidate.get("path") or not SHA256.fullmatch(str(candidate.get("file_sha256", ""))):
                errors.append(f"{label}: candidate source path or SHA-256 is missing")

        raw_ohlcv = raw.get("ohlcv", {})
        secondary = row.get("secondary_source") or {}
        secondary_values = secondary.get("values") or {}

        if disposition == MISSING_SECONDARY_DATE:
            candidate_values = candidate.get("values") if isinstance(candidate, dict) else None
            if not _valid_ohlcv(candidate_values):
                errors.append(f"{label}: retained third-party candidate evidence has invalid OHLCV geometry")
            if values is not None or row.get("selected_field_sources") is not None:
                errors.append(f"{label}: missing-secondary-date candidate must remain quarantined")
            if secondary.get("repository") != "sarojrana/nepse-data" or secondary.get("commit_sha") != SAROJRANA_COMMIT:
                errors.append(f"{label}: missing-secondary-date source pin mismatch")
            if secondary.get("selection_status") != MISSING_SECONDARY_DATE or secondary_values not in ({}, None):
                errors.append(f"{label}: missing-secondary-date row unexpectedly has matching secondary evidence")
            continue

        if not _valid_ohlcv(values):
            errors.append(f"{label}: research candidate OHLCV geometry is invalid")
        if disposition in {
            "secondary_duplicate_identical_candidate_open_in_range",
            "secondary_fields_match_candidate_open_in_range",
            "two_secondary_sources_agree_on_candidate",
            "candidate_matches_raw_secondary_close_is_invalid_sentinel",
        }:
            if not isinstance(candidate, dict) or candidate.get("values") != values:
                errors.append(f"{label}: selected research values differ from pinned candidate values")
            for field in ("high", "low", "close", "volume"):
                if _decimal(values[field], field) != _decimal(secondary_values.get(field), field):
                    if not (disposition == "candidate_matches_raw_secondary_close_is_invalid_sentinel" and field == "close" and _decimal(secondary_values.get(field), field) <= 0):
                        errors.append(f"{label}: candidate/secondary {field} does not reconcile")
            if disposition == "candidate_matches_raw_secondary_close_is_invalid_sentinel":
                for field in ("high", "low", "close", "volume"):
                    raw_name = field.capitalize()
                    if _decimal(values[field], field) != _decimal(raw_ohlcv.get(raw_name), raw_name):
                        errors.append(f"{label}: sentinel candidate {field} does not match the raw source")
        elif disposition == "secondary_fields_override_candidate_non_open_conflict":
            if not isinstance(candidate, dict) or _decimal(values["open"], "open") != _decimal(candidate.get("values", {}).get("open"), "candidate open"):
                errors.append(f"{label}: overridden candidate Open is not preserved")
            for field in ("high", "low", "close", "volume"):
                if _decimal(values[field], field) != _decimal(secondary_values.get(field), field):
                    errors.append(f"{label}: secondary override {field} does not reconcile")
        elif disposition == "secondary_archive_resolves_mixed_conflict_with_raw_open":
            if _decimal(values["open"], "open") != _decimal(raw_ohlcv.get("Open"), "raw Open"):
                errors.append(f"{label}: mixed-conflict resolution did not preserve raw Open")
            for field in ("high", "low", "close", "volume"):
                if _decimal(values[field], field) != _decimal(secondary_values.get(field), field):
                    errors.append(f"{label}: mixed-conflict secondary {field} does not reconcile")
        elif disposition == "secondary_archive_and_raw_open_high_resolve_conflict":
            if _decimal(values["open"], "open") != _decimal(raw_ohlcv.get("Open"), "raw Open") or _decimal(values["high"], "high") != _decimal(raw_ohlcv.get("High"), "raw High"):
                errors.append(f"{label}: raw Open/High evidence was not preserved")
            for field in ("low", "close", "volume"):
                if _decimal(values[field], field) != _decimal(secondary_values.get(field), field):
                    errors.append(f"{label}: secondary conflict {field} does not reconcile")

    if errors:
        raise ValueError("\n".join(errors))
    return {
        "rows_verified": len(rows),
        "evidence_backed_candidate_rows": summary["evidence_backed_candidate_rows"],
        "unresolved_rows": summary["unresolved_rows"],
        "missing_secondary_date_quarantined_rows": counts[MISSING_SECONDARY_DATE],
        "floorsheet_reconstructed_rows": counts[FLOOR],
        "non_trading_session_exclusions": counts[NON_TRADING],
        "raw_source_rows_unique": len(seen_source_rows),
        "canonical_promotion_allowed": False,
        "training_use_allowed": False,
        "production_use_allowed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = validate_overlay(json.loads(args.input.read_text(encoding="utf-8")))
    rendered = json.dumps(result, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

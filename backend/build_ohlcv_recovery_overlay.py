#!/usr/bin/env python3
"""Combine pinned OHLCV evidence into a row-level research recovery overlay.

No raw source data is changed. Candidate rows remain non-canonical, non-training,
and non-production until separately approved.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import date as date_type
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

def merge_floor_manifests(primary: dict[str, Any], additions: list[dict[str, Any]]) -> dict[str, Any]:
    merged = dict(primary)
    merged["source_repositories"] = dict(primary.get("source_repositories", {}))
    merged["floorsheet_files"] = list(primary.get("floorsheet_files", []))
    merged["records"] = list(primary.get("records", []))
    merged["non_trading_sessions"] = list(primary.get("non_trading_sessions", []))
    for addition in additions:
        for name, source in addition.get("source_repositories", {}).items():
            existing = merged["source_repositories"].get(name)
            if existing is not None and existing != source:
                raise ValueError(f"conflicting source repository pin for {name}")
            merged["source_repositories"][name] = source
        merged["floorsheet_files"].extend(addition.get("floorsheet_files", []))
        merged["records"].extend(addition.get("records", []))
        merged["non_trading_sessions"].extend(addition.get("non_trading_sessions", []))
    return merged


def build_overlay(
    saroj_report: dict[str, Any],
    candidate_report: dict[str, Any],
    floor_manifest: dict[str, Any],
    *,
    require_complete_inventory: bool = True,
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
    saroj_rows_by_key = unique_index(
        saroj_report.get("rows", []), "trade_date", "audited invalid OHLC"
    )

    expected_pins = {
        "smc": "ef9e217cd143f840ab22521b51293284d8e7a063",
        "sarojrana": "244b9225ebf73bc84c043691f3ab9751e4415e69",
        "socrateai": "ffcc5c12f25a8344ec4e08fe1ff699301ead7c69",
        "samir": "c20b9980baab0ab92dbba8c269d24d302188bc3f",
        "history": "c87b9d774fdd3ee46c3e96af9b72c810347ef47f",
    }
    observed_pins = {
        "smc": saroj_report.get("source", {}).get("smc_commit")
            or saroj_report.get("repositories", {}).get("jaljala044/nepse-smc-data", {}).get("commit_sha"),
        "sarojrana": saroj_report.get("source", {}).get("commit_sha"),
        "socrateai": candidate_report.get("external_source", {}).get("commit_sha"),
        "floorsheet_socrateai": floor_manifest.get("source_repositories", {}).get("socrateai", {}).get("commit_sha"),
        "floorsheet_samir": floor_manifest.get("source_repositories", {}).get("samir", {}).get("commit_sha"),
    }
    if floor_manifest.get("source_repositories", {}).get("history"):
        observed_pins["history"] = floor_manifest["source_repositories"]["history"].get("commit_sha")
    for source, observed in observed_pins.items():
        expected = expected_pins["socrateai" if source == "floorsheet_socrateai" else "samir" if source == "floorsheet_samir" else source]
        if observed != expected:
            raise ValueError(f"{source} source commit mismatch: expected {expected}, got {observed}")

    history_pin = floor_manifest.get("source_repositories", {}).get("history", {}).get("commit_sha")
    for floor in floor_rows:
        reconstructed = floor.get("reconstructed_from_floorsheets", {})
        if not _valid_candidate_ohlcv(reconstructed):
            raise ValueError(f"invalid floorsheet reconstruction geometry: {floor.get('symbol')} {floor.get('date')}")
        verification = floor.get("verification", {})
        historical_markers = any(
            verification.get(field) is not None
            for field in ("source_commit_sha", "source_path", "source_git_blob_sha",
                          "duplicate_transaction_ids", "volume_sum")
        )
        if historical_markers or verification.get("source_repository") == "rajeevpaudel/nepse-history":
            if verification.get("source_repository") != "rajeevpaudel/nepse-history":
                raise ValueError(f"historical floorsheet repository identity missing for {floor.get('symbol')} {floor.get('date')}")
            if verification.get("source_commit_sha") != history_pin or history_pin != expected_pins["history"]:
                raise ValueError(f"historical floorsheet commit mismatch for {floor.get('symbol')} {floor.get('date')}")
            if floor.get("source_row", {}).get("commit_sha") != expected_pins["smc"]:
                raise ValueError(f"historical reconstruction raw-source pin mismatch for {floor.get('symbol')} {floor.get('date')}")
            source_path = str(verification.get("source_path") or "")
            session = str(floor.get("date") or "")
            if Path(source_path).name != f"{session}.csv" or Path(source_path).parent.name != session[:4]:
                raise ValueError(f"historical floorsheet path/session mismatch for {floor.get('symbol')} {session}")
            blob = str(verification.get("source_git_blob_sha", ""))
            if len(blob) != 40 or any(ch not in "0123456789abcdef" for ch in blob.lower()):
                raise ValueError(f"historical floorsheet Git blob pin missing for {floor.get('symbol')} {floor.get('date')}")
            if verification.get("duplicate_transaction_ids") != 0:
                raise ValueError(f"duplicate transaction IDs in historical floorsheet for {floor.get('symbol')} {floor.get('date')}")
            if verification.get("matched_trade_count") != reconstructed.get("trades"):
                raise ValueError(f"historical floorsheet trade count mismatch for {floor.get('symbol')} {floor.get('date')}")
            if verification.get("volume_sum") != reconstructed.get("volume"):
                raise ValueError(f"historical floorsheet volume mismatch for {floor.get('symbol')} {floor.get('date')}")
        else:
            if (
                verification.get("source_a") != "SocrateAI floorsheet"
                or verification.get("source_b") != "SamirWagle floorsheet"
                or verification.get("exact_contract_id_match") is not True
                or verification.get("missing_contract_ids") != 0
                or verification.get("extra_contract_ids") != 0
                or verification.get("field_mismatches") != 0
                or verification.get("matched_trade_count") != reconstructed.get("trades")
            ):
                raise ValueError(f"dual-archive floorsheet verification schema incomplete for {floor.get('symbol')} {floor.get('date')}")
            dated_files = {
                item.get("date"): item for item in floor_manifest.get("floorsheet_files", [])
            }
            files_for_day = dated_files.get(floor.get("date"), {})
            for source_name in ("socrateai", "samir"):
                source_file = files_for_day.get(source_name, {})
                source_path = str(source_file.get("path") or "")
                if Path(source_path).name != f"floorsheet_{floor.get('date')}.csv":
                    raise ValueError(f"{source_name} floorsheet path/session mismatch for {floor.get('symbol')} {floor.get('date')}")

    # Bind every recovery manifest row to its exact pinned invalid source occurrence.
    for floor in floor_rows:
        key = (str(floor.get("symbol", "")).upper(), str(floor.get("date", "")))
        audited = saroj_rows_by_key.get(key)
        if audited is None:
            raise ValueError(f"floorsheet reconstruction is not present in audited invalid-row inventory: {key}")
        source_row = floor.get("source_row", {})
        expected_identity = {
            "repository": "jaljala044/nepse-smc-data",
            "commit_sha": audited.get("smc_source_commit"),
            "path": audited.get("smc_source_path"),
            "file_sha256": audited.get("smc_source_file_sha256"),
            "csv_line": audited.get("smc_source_csv_line"),
        }
        for field, expected in expected_identity.items():
            actual = source_row.get(field)
            if expected is None or actual is None or str(actual) != str(expected):
                raise ValueError(f"floorsheet source occurrence {field} mismatch for {key}")
        declared_raw = source_row.get("raw_ohlcv", {})
        audited_raw = audited.get("smc_raw_ohlcv", {})
        for field in ("Open", "High", "Low", "Close", "Volume"):
            declared_value = dec(declared_raw.get(field))
            audited_value = dec(audited_raw.get(field))
            if declared_value is None or audited_value is None or declared_value != audited_value:
                raise ValueError(f"floorsheet raw {field} mismatch against audited source row for {key}")

    non_trading_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for item in floor_manifest.get("non_trading_sessions", []):
        key = (str(item.get("symbol", "")).upper(), str(item.get("date", "")))
        if not all(key) or key in non_trading_by_key:
            raise ValueError(f"duplicate or invalid non-trading-session key: {key}")
        if date_type.fromisoformat(key[1]).weekday() != 5:
            raise ValueError(f"non-trading exclusion is not a Saturday: {key}")
        evidence = item.get("history_source", {})
        if evidence.get("repository") != "rajeevpaudel/nepse-history" or evidence.get("commit_sha") != history_pin:
            raise ValueError(f"non-trading-session source pin mismatch: {key}")
        if evidence.get("floorsheet_transaction_count") != 0 or evidence.get("daily_ohlcv_record_count") != 0:
            raise ValueError(f"non-trading-session evidence is incomplete: {key}")
        if len(str(evidence.get("floorsheet_git_blob_sha", ""))) != 40 or len(str(evidence.get("daily_ohlcv_git_blob_sha", ""))) != 40:
            raise ValueError(f"non-trading-session file hashes are missing: {key}")
        if item.get("status") != "no_trading_session_evidenced" or item.get("canonical_action") != "exclude_from_trading_sessions":
            raise ValueError(f"non-trading-session disposition is invalid: {key}")
        if key in floors:
            raise ValueError(f"non-trading session also has floor transactions: {key}")
        non_trading_by_key[key] = item

    output: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    saroj_keys: set[tuple[str, str]] = set()

    for row in saroj_report.get("rows", []):
        key = (row["symbol"], row["trade_date"])
        saroj_keys.add(key)
        candidate = candidates.get(key)
        floor = floors.get(key)
        non_trading = non_trading_by_key.get(key)
        secondary = row.get("secondary_values", {})
        selected_secondary = secondary
        status = row["status"]
        selected_values = None

        if floor is not None:
            disposition = "floor_transaction_reconstructed"
            selected_values = floor["reconstructed_from_floorsheets"]
        elif non_trading is not None:
            disposition = "non_trading_session_excluded"
        elif status in ("secondary_non_open_fields_match_open_unresolved", "secondary_duplicate_identical_rows", "secondary_date_duplicate_ambiguous"):
            if status == "secondary_date_duplicate_ambiguous":
                secondary_rows = row.get("secondary_rows")
                if not isinstance(secondary_rows, list) or len(secondary_rows) < 2:
                    disposition = "secondary_date_duplicate_ambiguous_evidence_incomplete"
                elif candidate is None:
                    disposition = "secondary_date_duplicate_ambiguous_without_candidate"
                else:
                    candidate_values = candidate.get("candidate_evidence", {}).get("values", {})
                    matching_secondary_rows = _matching_secondary_rows(candidate, secondary_rows)
                    if len(matching_secondary_rows) == 1:
                        disposition = "secondary_duplicate_ambiguous_candidate_disambiguated"
                        selected_secondary = matching_secondary_rows[0]
                        selected_values = candidate_values
                    else:
                        disposition = "secondary_date_duplicate_ambiguous"
            elif candidate is None:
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
                    selected_secondary = matching_secondary_rows[0]
                    if status == "secondary_duplicate_identical_rows":
                        disposition = "secondary_duplicate_identical_candidate_open_in_range"
                    else:
                        disposition = "secondary_fields_match_candidate_open_in_range"
                    selected_values = candidate_values
                else:
                    raw = row.get("smc_raw_ohlcv") or {}
                    merged = _merge_secondary_with_open(candidate_values.get("open"), secondary)
                    if merged and _raw_non_open_matches_secondary(raw, secondary):
                        disposition = "secondary_fields_override_candidate_non_open_conflict"
                        selected_values = merged
                    else:
                        disposition = "candidate_disagrees_with_secondary_fields"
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
            # A valid third-party candle cannot replace missing same-session
            # corroboration. Retain the candidate as evidence, but quarantine it.
            disposition = (
                "secondary_date_missing_candidate_quarantined"
                if candidate is not None
                else "secondary_date_missing"
            )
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
            elif disposition == "secondary_duplicate_ambiguous_candidate_disambiguated":
                selected_field_sources = {"open": "socrateai_candidate", **{field: "socrateai_candidate_plus_unique_sarojrana_secondary_match" for field in ("high", "low", "close", "volume")}}
            elif disposition in ("secondary_archive_resolves_missing_candidate_with_raw_open", "secondary_archive_resolves_mixed_conflict_with_raw_open"):
                selected_field_sources = {"open": "smc_raw_source", "high": "sarojrana_secondary", "low": "sarojrana_secondary", "close": "sarojrana_secondary", "volume": "sarojrana_secondary"}
            elif disposition == "secondary_archive_and_raw_open_high_resolve_conflict":
                selected_field_sources = {"open": "smc_raw_source", "high": "smc_raw_source_and_sarojrana_secondary_bound", "low": "sarojrana_secondary", "close": "sarojrana_secondary", "volume": "sarojrana_secondary"}
            else:
                selected_field_sources = {"open": "socrateai_candidate", "high": "socrateai_candidate", "low": "socrateai_candidate", "close": "socrateai_candidate", "volume": "socrateai_candidate"}

        if disposition == "floor_transaction_reconstructed":
            verification = floor.get("verification", {})
            selected_field_sources = {field: verification.get("source_repository") or "SocrateAI and SamirWagle pinned floorsheets" for field in ("open", "high", "low", "close", "volume")}
        elif disposition == "non_trading_session_excluded":
            selected_field_sources = None

        if floor is not None:
            raw_source = dict(floor["source_row"])
            # Normalize the historical manifest's raw_ohlcv key to the
            # overlay schema's single raw_source.ohlcv field.
            raw_source["ohlcv"] = raw_source.pop("raw_ohlcv", raw_source.get("ohlcv"))
            raw_source["audited_trade_date"] = row["trade_date"]
        else:
            raw_source = {
                "repository": "jaljala044/nepse-smc-data",
                "commit_sha": row.get("smc_source_commit"),
                "path": row.get("smc_source_path"),
                "file_sha256": row.get("smc_source_file_sha256"),
                "csv_line": row.get("smc_source_csv_line"),
                "ohlcv": row.get("smc_raw_ohlcv"),
            }

        output.append({
            "symbol": row["symbol"],
            "trade_date": row["trade_date"],
            "disposition": disposition,
            "selected_field_sources": selected_field_sources,
            "raw_source": raw_source,
            "secondary_source": ({
                "repository": floor.get("verification", {}).get("source_repository") or "socrateai-official/nepse-open-data; SamirWagle/Nepse-All-Scraper",
                "commit_sha": floor.get("verification", {}).get("source_commit_sha") or None,
                "path": floor.get("verification", {}).get("source_path"),
                "git_blob_sha1": floor.get("verification", {}).get("source_git_blob_sha"),
            } if floor is not None else {
                "repository": row.get("secondary_source_repository"),
                "commit_sha": row.get("secondary_source_commit"),
                "path": row.get("secondary_source_path"),
                "file_sha256": row.get("secondary_source_file_sha256"),
                "git_blob_sha1": row.get("secondary_source_git_blob_sha1"),
                "values": selected_secondary,
                "rows": row.get("secondary_rows") if status == "secondary_date_duplicate_ambiguous" else None,
                "selection_status": disposition,
            }),
            "candidate_source": (
                candidate.get("candidate_evidence") if candidate else None
            ),
            "research_candidate_ohlcv": selected_values,
            "floorsheet_evidence": floor,
            "non_trading_session_evidence": non_trading,
            "canonical_promotion_allowed": False,
            "training_use_allowed": False,
            "production_use_allowed": False,
        })
        counts[disposition] = counts.get(disposition, 0) + 1

    for key, floor in floors.items():
        if key in saroj_keys:
            continue
        output.append({
            "symbol": floor["symbol"],
            "trade_date": floor["date"],
            "disposition": "floor_transaction_reconstructed",
            "selected_field_sources": {field: floor.get("verification", {}).get("source_repository", "SocrateAI and SamirWagle pinned floorsheets") for field in ("open", "high", "low", "close", "volume")},
            "raw_source": floor["source_row"],
            "secondary_source": {
                "repository": floor.get("verification", {}).get("source_repository", "socrateai-official/nepse-open-data; SamirWagle/Nepse-All-Scraper"),
                "commit_sha": floor.get("verification", {}).get("source_commit_sha"),
                "path": floor.get("verification", {}).get("source_path"),
                "git_blob_sha1": floor.get("verification", {}).get("source_git_blob_sha"),
                "socrateai_commit": floor_manifest.get("source_repositories", {}).get("socrateai", {}).get("commit_sha"),
                "samir_commit": floor_manifest.get("source_repositories", {}).get("samir", {}).get("commit_sha"),
            },
            "floorsheet_evidence": floor,
            "non_trading_session_evidence": None,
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
        "secondary_archive_resolves_missing_candidate_with_raw_open",
        "secondary_fields_override_candidate_non_open_conflict",
        "secondary_archive_resolves_mixed_conflict_with_raw_open",
        "candidate_matches_raw_secondary_close_is_invalid_sentinel",
        "secondary_archive_and_raw_open_high_resolve_conflict",
        "two_secondary_sources_agree_on_candidate",
        "floor_transaction_reconstructed",
    }
    candidate_rows = sum(1 for item in output if item["disposition"] in candidate_dispositions)
    non_trading_exclusions = sum(1 for item in output if item["disposition"] == "non_trading_session_excluded")
    unresolved_rows = len(output) - candidate_rows - non_trading_exclusions
    if require_complete_inventory and len(output) != 1331:
        raise ValueError(f"expected 1,331 unique invalid OHLC rows, got {len(output)}")
    if candidate_rows + non_trading_exclusions + unresolved_rows != len(output):
        raise ValueError("evidence disposition counts do not reconcile to unique invalid rows")
    return {
        "schema_version": "1.0",
        "mode": "research_only_field_recovery_overlay",
        "disposition_policy": {
            "secondary_date_missing": "unresolved_quarantined_even_if_third_party_candidate_geometry_is_valid",
            "authority": "latest owner directive 2026-12-20",
            "canonical_promotion_allowed": False,
            "training_use_allowed": False,
            "production_use_allowed": False,
        },
        "summary": {
            "invalid_rows": len(output),
            "evidence_backed_candidate_rows": candidate_rows,
            "unresolved_rows": unresolved_rows,
            "non_trading_session_exclusions": non_trading_exclusions,
            "rows_by_disposition": dict(sorted(counts.items())),
        },
        "sources": {
            "smc_commit": "ef9e217cd143f840ab22521b51293284d8e7a063",
            "sarojrana_commit": "244b9225ebf73bc84c043691f3ab9751e4415e69",
            "socrateai_commit": "ffcc5c12f25a8344ec4e08fe1ff699301ead7c69",
            "floorsheet_socrateai_commit": "ffcc5c12f25a8344ec4e08fe1ff699301ead7c69",
            "floorsheet_samir_commit": "c20b9980baab0ab92dbba8c269d24d302188bc3f",
            "historical_floorsheet_commit": "c87b9d774fdd3ee46c3e96af9b72c810347ef47f",
        },
        "limitations": [
            "The 1,239 rows with secondary non-open-field agreement and 22 rows with two-source agreement still have candidate Open values, not historical transaction-level verification.",
            "The 13 2026 floor-sheet rows are reconstructed from exact matching transaction records across two pinned archives; the archives may share an upstream feed.",
            "The 10 historical rows are reconstructed from a single pinned third-party transaction archive; source commit and Git blob hashes are retained, but no exchange-origin attestation is claimed.",
            "One Saturday row is excluded from trading sessions because both pinned daily and floorsheet files contain zero records.",
            f"The {unresolved_rows} unresolved rows require more evidence and are not filled.",
            "No raw source, canonical dataset, training dataset, or production dataset is modified.",
        ],
        "rows": output,
    }


def write_recovery_outputs(report: dict[str, Any], output_path: Path) -> None:
    """Publish a checksummed JSON/CSV pair; the manifest is the final commit marker."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    unresolved_path = output_path.with_name("ohlcv-recovery-unresolved.csv")
    manifest_path = output_path.with_name(output_path.stem + ".manifest.json")
    csv_temp = unresolved_path.with_name(unresolved_path.name + ".tmp")
    json_temp = output_path.with_name(output_path.name + ".tmp")
    manifest_temp = manifest_path.with_name(manifest_path.name + ".tmp")
    unresolved = [
        row for row in report["rows"]
        if row["research_candidate_ohlcv"] is None
        and row["disposition"] != "non_trading_session_excluded"
    ]
    try:
        with csv_temp.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=["symbol", "trade_date", "disposition"])
            writer.writeheader()
            writer.writerows({key: row[key] for key in writer.fieldnames} for row in unresolved)
            stream.flush()
        json_temp.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if csv_temp.stat().st_size <= 0 or json_temp.stat().st_size <= 0:
            raise ValueError("recovery artifact pair contains an empty file")
        manifest = {
            "schema": "nepse_ohlcv_recovery_artifact_manifest.v1",
            "complete": True,
            "row_count": len(report["rows"]),
            "unresolved_row_count": len(unresolved),
            "files": {
                output_path.name: {
                    "sha256": hashlib.sha256(json_temp.read_bytes()).hexdigest(),
                    "size_bytes": json_temp.stat().st_size,
                    "row_count": len(report["rows"]),
                },
                unresolved_path.name: {
                    "sha256": hashlib.sha256(csv_temp.read_bytes()).hexdigest(),
                    "size_bytes": csv_temp.stat().st_size,
                    "row_count": len(unresolved),
                },
            },
        }
        manifest_temp.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        # Keep the previous checksummed pair intact until every replacement member
        # has been staged and verified. From this point onward, the manifest is
        # invalidated before either member changes and is republished last.
        manifest_path.unlink(missing_ok=True)
        csv_temp.replace(unresolved_path)
        json_temp.replace(output_path)
        manifest_temp.replace(manifest_path)
    finally:
        csv_temp.unlink(missing_ok=True)
        json_temp.unlink(missing_ok=True)
        manifest_temp.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sarojrana-report", type=Path, required=True)
    parser.add_argument("--candidate-report", type=Path, required=True)
    parser.add_argument("--floor-manifest", type=Path, required=True)
    parser.add_argument("--additional-floor-manifest", type=Path, action="append", default=[])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    floor_manifest = json.loads(args.floor_manifest.read_text(encoding="utf-8"))
    additions = [json.loads(path.read_text(encoding="utf-8")) for path in args.additional_floor_manifest]
    floor_manifest = merge_floor_manifests(floor_manifest, additions)
    report = build_overlay(
        json.loads(args.sarojrana_report.read_text(encoding="utf-8")),
        json.loads(args.candidate_report.read_text(encoding="utf-8")),
        floor_manifest,
    )
    write_recovery_outputs(report, args.output)
    print(json.dumps(report["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

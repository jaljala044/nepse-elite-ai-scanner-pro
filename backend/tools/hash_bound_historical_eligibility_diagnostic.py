#!/usr/bin/env python3
"""Read-only, hash-bound historical eligibility diagnostic.

This tool reconciles a certification ledger with exact-key turnover and
corporate-action evidence files. It never mutates a database or changes
certification/admission fields. Sidecar presence is reported separately from
the ledger's turnover verdict; CA event classifications never become CA
clearance automatically.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

SHA256 = re.compile(r"^[0-9a-f]{64}$")
KEY = ("symbol", "security_id", "trade_date")
SCHEMA = "nepse-historical-eligibility-inputs/1"


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest(path: Path) -> dict:
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise ValueError("unsupported_input_manifest_schema")
    generation = doc.get("generation_id")
    if not isinstance(generation, str) or not generation.strip():
        raise ValueError("generation_id_required")
    inputs = doc.get("inputs")
    if not isinstance(inputs, dict) or set(inputs) != {"ledger", "turnover", "corporate_actions"}:
        raise ValueError("manifest_must_bind_exactly_three_inputs")
    root = path.parent.resolve()
    verified = {}
    for name, entry in inputs.items():
        if not isinstance(entry, dict):
            raise ValueError(f"{name}_manifest_entry_invalid")
        rel = entry.get("path")
        expected = entry.get("sha256")
        size = entry.get("bytes")
        if not isinstance(rel, str) or not rel or Path(rel).is_absolute():
            raise ValueError(f"{name}_path_invalid")
        if not isinstance(expected, str) or not SHA256.fullmatch(expected):
            raise ValueError(f"{name}_sha256_invalid")
        if type(size) is not int or size < 0:
            raise ValueError(f"{name}_bytes_invalid")
        candidate = (root / rel).resolve()
        if root not in candidate.parents:
            raise ValueError(f"{name}_path_escapes_manifest_root")
        if not candidate.is_file():
            raise ValueError(f"{name}_file_missing")
        actual_size = candidate.stat().st_size
        if actual_size != size:
            raise ValueError(f"{name}_byte_count_mismatch")
        actual_hash = digest(candidate)
        if actual_hash != expected:
            raise ValueError(f"{name}_sha256_mismatch")
        verified[name] = candidate
    return {"generation_id": generation, "files": verified,
            "manifest_sha256": digest(path)}


def rows(path: Path, required: set[str]):
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            raise ValueError(f"csv_required_columns_missing:{path.name}")
        for line, row in enumerate(reader, start=2):
            yield line, row


def key_of(row: dict, source: str, line: int) -> tuple[str, str, str]:
    key = tuple((row.get("date" if source == "corporate_actions" and k == "trade_date" else k) or "").strip() for k in KEY)
    if not all(key):
        raise ValueError(f"{source}_empty_key_line_{line}")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", key[2]):
        raise ValueError(f"{source}_invalid_trade_date_line_{line}")
    return key


def load_unique_turnover(path: Path) -> dict:
    result = {}
    for line, row in rows(path, set(KEY) | {"turnover"}):
        key = key_of(row, "turnover", line)
        if key in result:
            raise ValueError(f"turnover_duplicate_exact_key:{key}")
        try:
            value = Decimal(row["turnover"])
        except (InvalidOperation, TypeError):
            raise ValueError(f"turnover_invalid_numeric_line_{line}") from None
        if not value.is_finite() or value < 0:
            raise ValueError(f"turnover_invalid_domain_line_{line}")
        result[key] = str(value)
    return result


def load_ca(path: Path) -> dict:
    # Multiple event rows per security/session are retained as a sorted set.
    result = defaultdict(set)
    for line, row in rows(path, {"date", "symbol", "security_id", "record_decision"}):
        key = key_of(row, "corporate_actions", line)
        decision = (row.get("record_decision") or "").strip()
        if not decision:
            raise ValueError(f"corporate_actions_decision_missing_line_{line}")
        result[key].add(decision)
    return {key: sorted(values) for key, values in result.items()}


def diagnose(manifest_path: Path) -> tuple[dict, list[dict]]:
    bound = load_manifest(manifest_path)
    ledger_path = bound["files"]["ledger"]
    turnover = load_unique_turnover(bound["files"]["turnover"])
    ca = load_ca(bound["files"]["corporate_actions"])
    seen = set()
    output = []
    dimension_counts = Counter()
    ledger_rows = 0
    sidecar_hits = 0
    ca_hits = 0
    for line, row in rows(ledger_path, set(KEY) | {
        "ca_clearance", "point_in_time", "adjusted_series_eligible",
        "turnover_evidence", "eligible", "admission_authority"
    }):
        ledger_rows += 1
        key = key_of(row, "ledger", line)
        if key in seen:
            raise ValueError(f"ledger_duplicate_exact_key:{key}")
        seen.add(key)
        has_turnover = key in turnover
        ca_decisions = ca.get(key, [])
        sidecar_hits += int(has_turnover)
        ca_hits += int(bool(ca_decisions))
        original_turnover = (row.get("turnover_evidence") or "UNKNOWN").strip()
        turnover_diagnostic = original_turnover
        if has_turnover and original_turnover == "SOURCE_TURNOVER_MISSING":
            turnover_diagnostic = "SIDECAR_PRESENT_NOT_CARRIED"
        blockers = []
        for field in ("ca_clearance", "point_in_time", "adjusted_series_eligible",
                      "admission_authority"):
            value = (row.get(field) or "UNKNOWN").strip()
            if value != "VERIFIED":
                blockers.append(f"{field}:{value}")
                dimension_counts[f"{field}:{value}"] += 1
        if original_turnover not in {"VERIFIED", "CORROBORATED"}:
            blockers.append(f"turnover_evidence:{turnover_diagnostic}")
            dimension_counts[f"turnover_evidence:{turnover_diagnostic}"] += 1
        if row.get("eligible") != "ELIGIBLE":
            blockers.append(f"ledger_eligible:{(row.get('eligible') or 'UNKNOWN').strip()}")
        output.append({
            "symbol": key[0], "security_id": key[1], "trade_date": key[2],
            "ledger_eligible": row.get("eligible", "UNKNOWN"),
            "ledger_turnover_evidence": original_turnover,
            "turnover_sidecar_present": "true" if has_turnover else "false",
            "turnover_sidecar_value": turnover.get(key, ""),
            "turnover_diagnostic": turnover_diagnostic,
            "ca_ledger_status": row.get("ca_clearance", "UNKNOWN"),
            "ca_artifact_decisions": "|".join(ca_decisions),
            "ca_artifact_present": "true" if ca_decisions else "false",
            "point_in_time": row.get("point_in_time", "UNKNOWN"),
            "adjusted_series_eligible": row.get("adjusted_series_eligible", "UNKNOWN"),
            "admission_authority": row.get("admission_authority", "UNKNOWN"),
            "blockers": "|".join(blockers),
        })
    summary = {
        "schema": "nepse-historical-eligibility-diagnostic/1",
        "generation_id": bound["generation_id"],
        "manifest_sha256": bound["manifest_sha256"],
        "input_sha256": {name: digest(path) for name, path in bound["files"].items()},
        "ledger_rows": ledger_rows,
        "unique_ledger_keys": len(seen),
        "turnover_sidecar_rows": len(turnover),
        "turnover_exact_key_overlap": sidecar_hits,
        "turnover_sidecar_orphans": len(set(turnover) - seen),
        "corporate_action_rows_by_key": len(ca),
        "corporate_action_exact_key_overlap": ca_hits,
        "corporate_action_orphans": len(set(ca) - seen),
        "blocker_counts": dict(sorted(dimension_counts.items())),
        "eligible_records": 0,
        "admitted_records": 0,
        "admission_changed": False,
        "production_promotion_allowed": False,
        "mode": "READ_ONLY_DIAGNOSTIC",
    }
    return summary, output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--summary-out", required=True, type=Path)
    parser.add_argument("--records-out", required=True, type=Path)
    args = parser.parse_args()
    summary, records = diagnose(args.manifest)
    args.summary_out.parent.mkdir(parents=True, exist_ok=True)
    args.records_out.parent.mkdir(parents=True, exist_ok=True)
    args.summary_out.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n",
                                encoding="utf-8")
    fields = list(records[0]) if records else [
        "symbol", "security_id", "trade_date", "ledger_eligible",
        "ledger_turnover_evidence", "turnover_sidecar_present",
        "turnover_sidecar_value", "turnover_diagnostic", "ca_ledger_status",
        "ca_artifact_decisions", "ca_artifact_present", "point_in_time",
        "adjusted_series_eligible", "admission_authority", "blockers"
    ]
    with args.records_out.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)
    print(f"PASS: read-only diagnostic {summary['generation_id']} "
          f"ledger={summary['ledger_rows']} turnover_overlap={summary['turnover_exact_key_overlap']} "
          f"CA_overlap={summary['corporate_action_exact_key_overlap']} admitted=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Provisioning adapter: master-data security-master CSV -> runtime JSON.

Converts the approved master-data ``security_master.csv`` artifact into the
``NEPSE_SECURITY_MASTER_JSON`` record list consumed by the portfolio
evidence boundary. The mapping is deliberately fail-closed:

- ``stable_id_verified`` / ``effective_date_verified`` are set only for
  ``verified_primary_notice`` lifecycle rows backed by the official NEPSE
  classification capture; secondary or unverified rows always emit
  ``False`` and therefore can never resolve a verified identity.
- ``effective_date_verified`` additionally requires a populated
  ``lifecycle_valid_from``.
- ``valid_from`` falls back to ``classification_trading_start_date`` only
  as the record's coverage boundary; it never upgrades verification.
- Any row that cannot be mapped or validated aborts the export — partial
  or silently degraded masters are never emitted.

Usage (from ``backend/``)::

    python build_security_master_runtime_config.py \
        --input ../Nepse-master-data/security_master/security_master.csv \
        --output /etc/nepse/security_master.json \
        --report /var/log/security_master_runtime_report.json

The emitted JSON is configuration input, not an admission decision:
``admitted_records`` semantics are unchanged and review-only until the
release gate approves.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from app import temporal_registry

_STATUS_MAP = {"A": "active", "S": "suspended", "D": "delisted",
               "I": "inactive", "P": "pending"}
_INSTRUMENT_MAP = {"equity": "equity", "mutual_fund": "mutual_fund",
                   "mutual fund": "mutual_fund",
                   "non_convertible_debenture": "non_convertible_debenture",
                   "debenture": "non_convertible_debenture",
                   "convertible_debenture": "convertible_debenture",
                   "preference_share": "preference_share",
                   "other": "other"}
_TIER_MAP = {
    "verified_primary_notice": "primary_nepse_notice",
    "verified_secondary_notice": "secondary_notice",
    "verified_secondary_first_trade_archive_match":
        "secondary_first_trade_archive_match",
    "unverified": "current_snapshot_only",
}
_REQUIRED_COLUMNS = {
    "security_id", "symbol", "instrument_type", "active_status",
    "classification_trading_start_date", "lifecycle_valid_from",
    "lifecycle_valid_to", "lifecycle_evidence_status",
    "lifecycle_evidence_uri",
}


def _parse_day(value: str) -> date | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def convert_row(row: dict, *, line: int) -> tuple[dict | None, list[str]]:
    """Map one master-data CSV row to a runtime record dict.

    Returns (record, errors). Exactly one of record/errors is meaningful;
    errors are non-empty whenever the row cannot be emitted safely.
    """
    errors: list[str] = []
    tag = f"line {line} ({row.get('symbol') or '?'})"
    missing = _REQUIRED_COLUMNS - set(row)
    if missing:
        return None, [f"{tag}: missing columns {sorted(missing)}"]

    symbol = str(row.get("symbol") or "").strip().upper()
    if not symbol:
        errors.append(f"{tag}: empty symbol")
    sid = str(row.get("security_id") or "").strip()
    if not sid.isdigit() or int(sid) < 1:
        errors.append(f"{tag}: security_id must be a positive integer")

    instrument = str(row.get("instrument_type") or "").strip().lower()
    instrument_type = _INSTRUMENT_MAP.get(instrument)
    if instrument_type is None:
        errors.append(f"{tag}: unmapped instrument_type {instrument!r}")

    status = _STATUS_MAP.get(str(row.get("active_status") or "").strip().upper())
    if status is None:
        errors.append(f"{tag}: unmapped active_status "
                      f"{row.get('active_status')!r}")

    evidence_status = str(row.get("lifecycle_evidence_status") or "").strip()
    tier = _TIER_MAP.get(evidence_status)
    if tier is None:
        errors.append(f"{tag}: unmapped lifecycle_evidence_status "
                      f"{evidence_status!r}")

    lifecycle_from = _parse_day(row.get("lifecycle_valid_from"))
    coverage_from = lifecycle_from or _parse_day(
        row.get("classification_trading_start_date"))
    if coverage_from is None:
        errors.append(f"{tag}: no usable valid_from date")
    valid_to = _parse_day(row.get("lifecycle_valid_to"))
    if valid_to is not None and coverage_from is not None \
            and valid_to < coverage_from:
        errors.append(f"{tag}: valid_to precedes valid_from")

    uri = str(row.get("lifecycle_evidence_uri") or "").strip()
    evidence_id = uri or f"master-data-security-master:{sid}"

    primary = evidence_status == "verified_primary_notice"
    record = {
        "security_id": sid,
        "symbol": symbol,
        "instrument_type": instrument_type or "other",
        "status": status or "inactive",
        "valid_from": coverage_from.isoformat() if coverage_from else "1970-01-01",
        "valid_to": valid_to.isoformat() if valid_to else None,
        "evidence_id": evidence_id,
        "evidence_tier": tier or "unverified",
        # Only primary lifecycle evidence can verify identity or dates;
        # the trading-start fallback never upgrades either flag.
        "stable_id_verified": bool(primary and uri),
        "effective_date_verified": bool(primary and lifecycle_from),
    }
    if errors:
        return None, errors
    try:
        temporal_registry.SecurityMasterRecord(
            security_id=record["security_id"], symbol=record["symbol"],
            instrument_type=record["instrument_type"], status=record["status"],
            valid_from=date.fromisoformat(record["valid_from"]),
            valid_to=(date.fromisoformat(record["valid_to"])
                      if record["valid_to"] else None),
            evidence_id=record["evidence_id"],
            evidence_tier=record["evidence_tier"],
            stable_id_verified=record["stable_id_verified"],
            effective_date_verified=record["effective_date_verified"])
    except Exception as exc:
        return None, [f"{tag}: emitted record failed validation: {exc}"]
    return record, []


def build(input_path: Path) -> tuple[list[dict], dict, str]:
    raw = input_path.read_bytes()
    source_sha = hashlib.sha256(raw).hexdigest()
    records: list[dict] = []
    errors: list[str] = []
    with input_path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        for index, row in enumerate(reader, start=2):
            record, row_errors = convert_row(row, line=index)
            errors.extend(row_errors)
            if record is not None:
                records.append(record)
    report = {
        "source": str(input_path),
        "source_sha256": source_sha,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "record_count": len(records),
        "error_count": len(errors),
        "errors": errors[:50],
        "tier_counts": {},
        "stable_id_verified_count": 0,
        "effective_date_verified_count": 0,
        "admitted_records": 0,
        "note": "Derived runtime configuration only; not an admission "
                "decision. Secondary/unverified identities cannot resolve "
                "verified valuations.",
    }
    for record in records:
        tier = record["evidence_tier"]
        report["tier_counts"][tier] = report["tier_counts"].get(tier, 0) + 1
        report["stable_id_verified_count"] += int(record["stable_id_verified"])
        report["effective_date_verified_count"] += int(
            record["effective_date_verified"])
    return records, report, source_sha


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", required=True, type=Path,
                        help="master-data security_master.csv path")
    parser.add_argument("--output", required=True, type=Path,
                        help="destination NEPSE_SECURITY_MASTER_JSON file")
    parser.add_argument("--report", type=Path,
                        help="optional JSON provisioning report path")
    args = parser.parse_args(argv)

    if not args.input.is_file():
        print(f"error: input not found: {args.input}", file=sys.stderr)
        return 2
    records, report, _ = build(args.input)
    if report["error_count"]:
        print(json.dumps(report, indent=2, sort_keys=True))
        print("error: refusing to emit a partially mapped security master",
              file=sys.stderr)
        return 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(records, indent=2) + "\n")
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2, sort_keys=True)
                               + "\n")
    print(json.dumps({k: report[k] for k in
                      ("record_count", "tier_counts",
                       "stable_id_verified_count",
                       "effective_date_verified_count", "source_sha256")},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

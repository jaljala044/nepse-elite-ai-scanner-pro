"""Provisioning adapter: OHLCV exception ledger (schema 1.1) -> runtime
quarantine ledger (schema 1.0) for ``NEPSE_QUARANTINE_LEDGER``.

The portfolio evidence boundary pins a strict runtime ledger
(``quarantine_guard.quarantine_keys``): ``schema_version`` must be ``1.0``,
``counts.total_exception_records`` must equal the exception count, and
``source_audit.repositories`` must contain exactly the two pinned upstream
repositories with 40-hex commit SHAs.

This converter fails closed:

- Only ``quarantined_unresolved`` dispositions are carried into the
  runtime ledger; resolved dispositions are counted in the report and
  never silently dropped without being reported.
- Any malformed exception row, count drift, missing/extra repository or
  non-hex digest aborts the export — a partial quarantine overlay is
  never emitted.
- The emitted file's SHA-256 is printed for pinning as
  ``NEPSE_QUARANTINE_LEDGER_SHA256``.

Usage (from ``backend/``)::

    python build_runtime_quarantine_ledger.py \
        --input ../data/evidence/ohlcv_exception_ledger.json \
        --output /etc/nepse/quarantine_ledger.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

from app.quarantine_guard import EXPECTED_QUARANTINE_REPOSITORIES

HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
QUARANTINED_DISPOSITIONS = {"quarantined_unresolved"}


def _canonical_day(value) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return value if parsed.isoformat() == value else None


def convert(ledger: dict) -> tuple[dict | None, dict, list[str]]:
    """Convert a schema-1.1 exception ledger to the strict runtime 1.0 form.

    Returns (runtime_ledger_or_None, report, errors)."""
    errors: list[str] = []
    report = {"input_schema_version": ledger.get("schema_version"),
              "input_exception_count": 0, "carried_count": 0,
              "excluded_resolved_count": 0, "excluded_other_disposition_count": 0,
              "repositories": [], "admitted_records": 0}
    if ledger.get("schema_version") != "1.1":
        return None, report, ["input schema_version must be '1.1'"]
    exceptions = ledger.get("exceptions")
    counts = ledger.get("counts")
    source_audit = ledger.get("source_audit")
    repositories = (source_audit or {}).get("repositories") \
        if isinstance(source_audit, dict) else None
    report_digest = (source_audit or {}).get("source_audit_report_sha256") \
        if isinstance(source_audit, dict) else None

    if not isinstance(exceptions, list):
        errors.append("exceptions must be a list")
        exceptions = []
    report["input_exception_count"] = len(exceptions)
    if not isinstance(counts, dict) or \
            counts.get("total_exception_records") != len(exceptions):
        errors.append("counts.total_exception_records does not match "
                      "exceptions length")
    if not isinstance(repositories, dict) or \
            set(repositories) != EXPECTED_QUARANTINE_REPOSITORIES:
        errors.append("source_audit.repositories must contain exactly "
                      f"{sorted(EXPECTED_QUARANTINE_REPOSITORIES)}")
        repositories = {}
    commits = {}
    for repo, meta in repositories.items():
        commit = meta.get("commit_sha") if isinstance(meta, dict) else None
        if not isinstance(commit, str) or not HEX40.match(commit.lower()):
            errors.append(f"invalid commit_sha for {repo}")
        else:
            commits[repo] = commit.lower()
    if not isinstance(report_digest, str) or not HEX64.match(report_digest):
        errors.append("source_audit_report_sha256 must be 64 lowercase hex")

    carried = []
    seen_ids = set()
    for index, row in enumerate(exceptions):
        tag = f"exceptions[{index}]"
        if not isinstance(row, dict):
            errors.append(f"{tag}: not an object")
            continue
        identity = row.get("exception_id")
        symbol = row.get("symbol")
        disposition = row.get("disposition")
        day = _canonical_day(row.get("trade_date"))
        if not isinstance(identity, str) or not identity.strip() \
                or identity in seen_ids:
            errors.append(f"{tag}: missing or duplicate exception_id")
            continue
        if not isinstance(symbol, str) or not symbol.strip():
            errors.append(f"{tag}: missing symbol")
            continue
        if day is None:
            errors.append(f"{tag}: trade_date must be canonical YYYY-MM-DD")
            continue
        if not isinstance(disposition, str) or not disposition.strip():
            errors.append(f"{tag}: missing disposition")
            continue
        seen_ids.add(identity)
        if disposition in QUARANTINED_DISPOSITIONS:
            carried.append({"exception_id": identity.strip(),
                            "symbol": symbol.strip().upper(),
                            "trade_date": day,
                            "disposition": disposition.strip()})
            report["carried_count"] += 1
        elif disposition.startswith("resolved"):
            report["excluded_resolved_count"] += 1
        else:
            report["excluded_other_disposition_count"] += 1
            errors.append(f"{tag}: unrecognized disposition {disposition!r}")
    report["repositories"] = sorted(commits)
    if errors:
        return None, report, errors
    runtime = {
        "schema_version": "1.0",
        "exceptions": sorted(carried,
                             key=lambda r: (r["symbol"], r["trade_date"],
                                            r["exception_id"])),
        "counts": {"total_exception_records": len(carried)},
        "source_audit": {
            "repositories": {repo: {"commit_sha": commits[repo]}
                             for repo in sorted(commits)},
            "source_audit_report_sha256": report_digest.lower(),
        },
    }
    return runtime, report, []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", required=True, type=Path,
                        help="schema-1.1 OHLCV exception ledger JSON")
    parser.add_argument("--output", required=True, type=Path,
                        help="destination runtime quarantine ledger JSON")
    parser.add_argument("--report", type=Path,
                        help="optional conversion report JSON path")
    args = parser.parse_args(argv)
    if not args.input.is_file():
        print(f"error: input not found: {args.input}", file=sys.stderr)
        return 2
    try:
        ledger = json.loads(args.input.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"error: input is not valid JSON: {exc}", file=sys.stderr)
        return 2
    if not isinstance(ledger, dict):
        print("error: input must be a JSON object", file=sys.stderr)
        return 2
    runtime, report, errors = convert(ledger)
    if errors:
        report["errors"] = errors[:50]
        print(json.dumps(report, indent=2, sort_keys=True))
        print("error: refusing to emit a partial quarantine overlay",
              file=sys.stderr)
        return 1
    payload = json.dumps(runtime, indent=2, sort_keys=True) + "\n"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(payload, encoding="utf-8")
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    report["output_sha256"] = digest
    report["pin_as"] = {
        "NEPSE_QUARANTINE_LEDGER": str(args.output.resolve()),
        "NEPSE_QUARANTINE_LEDGER_SHA256": digest,
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2, sort_keys=True)
                               + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in
                      ("carried_count", "excluded_resolved_count",
                       "excluded_other_disposition_count", "output_sha256")},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

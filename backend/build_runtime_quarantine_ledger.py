"""Provisioning adapter: OHLCV exception ledger (schema 1.1) -> runtime
quarantine ledger (schema 1.0) for ``NEPSE_QUARANTINE_LEDGER``.

The portfolio evidence boundary pins a strict runtime ledger
(``quarantine_guard.quarantine_keys``): ``schema_version`` must be ``1.0``,
``counts.total_exception_records`` must equal the exception count, and
``source_audit.repositories`` must contain exactly the two pinned upstream
repositories with 40-hex commit SHAs.

This converter fails closed:

- ``--expected-sha256`` must match the input artifact's SHA-256 before
  any conversion runs.
- Only ``quarantined_unresolved`` dispositions are carried into the
  runtime ledger. Exclusion is limited to the two explicitly authorized
  resolution dispositions; every other disposition aborts the export —
  no resolved-prefix or unknown status is silently dropped.
- Any malformed exception row, count drift, missing/extra repository or
  non-hex digest aborts the export — a partial quarantine overlay is
  never emitted.
- Output is published atomically (same-directory temp + ``os.replace``);
  a failed run never disturbs a previously valid artifact. The emitted
  file's SHA-256 is printed for pinning as
  ``NEPSE_QUARANTINE_LEDGER_SHA256``.

Usage (from ``backend/``)::

    python build_runtime_quarantine_ledger.py \
        --input ../data/evidence/ohlcv_exception_ledger.json \
        --expected-sha256 <64-hex> \
        --output /etc/nepse/quarantine_ledger.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

from app.quarantine_guard import EXPECTED_QUARANTINE_REPOSITORIES

HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
QUARANTINED_DISPOSITIONS = frozenset({"quarantined_unresolved"})
# Only these explicitly authorized resolutions may be excluded; anything
# else fails the export rather than being silently un-quarantined.
AUTHORIZED_RESOLVED_DISPOSITIONS = frozenset({
    "resolved_with_user_authoritative_evidence",
    "resolved_with_nepse_field_evidence",
})


def _canonical_day(value) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return value if parsed.isoformat() == value else None


def _atomic_write(path: Path, text: str) -> None:
    """Publish via same-directory temp file + os.replace; never clobber on error."""
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        finally:
            raise


def convert(ledger: dict) -> tuple[dict | None, dict, list[str]]:
    """Convert a schema-1.1 exception ledger to the strict runtime 1.0 form.

    Returns (runtime_ledger_or_None, report, errors)."""
    errors: list[str] = []
    report = {"input_schema_version": ledger.get("schema_version"),
              "input_exception_count": 0, "carried_count": 0,
              "excluded_authorized_resolved_count": 0,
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
        elif disposition in AUTHORIZED_RESOLVED_DISPOSITIONS:
            report["excluded_authorized_resolved_count"] += 1
        else:
            errors.append(f"{tag}: unauthorized disposition {disposition!r}")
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


def _valid_sha256(value: str) -> bool:
    return isinstance(value, str) and len(value) == 64 and \
        all(ch in "0123456789abcdef" for ch in value.lower())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", required=True, type=Path,
                        help="schema-1.1 OHLCV exception ledger JSON")
    parser.add_argument("--expected-sha256", required=True,
                        help="trusted SHA-256 of the input artifact")
    parser.add_argument("--output", required=True, type=Path,
                        help="destination runtime quarantine ledger JSON")
    parser.add_argument("--report", type=Path,
                        help="optional conversion report JSON path")
    args = parser.parse_args(argv)
    if not _valid_sha256(args.expected_sha256):
        print("error: --expected-sha256 must be 64 lowercase hex",
              file=sys.stderr)
        return 2
    if not args.input.is_file():
        print(f"error: input not found: {args.input}", file=sys.stderr)
        return 2
    # Hash and parse the same bytes — no file-substitution window.
    raw = args.input.read_bytes()
    source_sha = hashlib.sha256(raw).hexdigest()
    if source_sha != args.expected_sha256.lower():
        print("error: input sha256 does not match --expected-sha256",
              file=sys.stderr)
        return 2
    try:
        ledger = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        print(f"error: input is not valid JSON: {exc}", file=sys.stderr)
        return 2
    if not isinstance(ledger, dict):
        print("error: input must be a JSON object", file=sys.stderr)
        return 2
    runtime, report, errors = convert(ledger)
    report["input_sha256"] = source_sha
    report["expected_sha256"] = args.expected_sha256.lower()
    if errors:
        report["errors"] = errors[:50]
        print(json.dumps(report, indent=2, sort_keys=True))
        print("error: refusing to emit a partial quarantine overlay",
              file=sys.stderr)
        return 1
    payload = json.dumps(runtime, indent=2, sort_keys=True) + "\n"
    try:
        _atomic_write(args.output, payload)
    except OSError as exc:
        print(f"error: atomic publish failed: {exc}", file=sys.stderr)
        return 1
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    report["output_sha256"] = digest
    report["pin_as"] = {
        "NEPSE_QUARANTINE_LEDGER": str(args.output.resolve()),
        "NEPSE_QUARANTINE_LEDGER_SHA256": digest,
    }
    if args.report:
        try:
            _atomic_write(args.report,
                          json.dumps(report, indent=2, sort_keys=True) + "\n")
        except OSError as exc:
            print(f"warning: report write failed: {exc}", file=sys.stderr)
    print(json.dumps({k: report[k] for k in
                      ("carried_count", "excluded_authorized_resolved_count",
                       "output_sha256")},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

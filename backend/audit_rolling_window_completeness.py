"""CLI: rolling 3y/5y per-equity/session completeness audit (review-only).

Reads a pinned session calendar CSV, an effective-dated lifecycle coverage
CSV, and an optional coverage CSV (symbol,session_date rows with verified
observations), then emits a JSON completeness report. Never admits,
promotes, or authorizes anything.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

from app.historical_scope import audit_historical_windows
from app.rolling_window_completeness import audit_universe_window_completeness
from app.session_calendar import load_calendar


def load_lifecycle(path):
    equities = []
    skipped = []
    with open(path, newline="") as handle:
        for row in csv.DictReader(handle):
            status = row.get("valid_from_evidence_status", "")
            valid_from = row.get("valid_from", "")
            if not valid_from:
                skipped.append({"symbol": row.get("symbol"),
                                "reason": "no_effective_dated_valid_from"})
                continue
            lifecycle = {"listing_date": valid_from}
            if row.get("valid_to"):
                lifecycle["delisting_date"] = row["valid_to"]
            equities.append((row["symbol"], lifecycle))
    return equities, skipped


def load_coverage(path):
    coverage = {}
    if path is None:
        return coverage
    with open(path, newline="") as handle:
        for row in csv.DictReader(handle):
            symbol = (row.get("symbol") or row.get("security_id") or "").strip()
            day = (row.get("trade_date") or row.get("session_date") or "").strip()
            if symbol and day:
                coverage.setdefault(symbol, set()).add(day)
    return coverage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calendar", required=True)
    parser.add_argument("--lifecycle", required=True)
    parser.add_argument("--coverage", default=None,
                        help="CSV with symbol + trade_date/session_date columns")
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    calendar = load_calendar(Path(args.calendar))
    windows = audit_historical_windows(calendar, available_as_of=args.as_of)
    equities, skipped = load_lifecycle(args.lifecycle)
    coverage = load_coverage(args.coverage)
    report = audit_universe_window_completeness(
        equities=equities, windows=windows, coverage=coverage)
    def _sha(path):
        return hashlib.sha256(Path(path).read_bytes()).hexdigest() if path else None

    report.update({
        "as_of": args.as_of,
        "calendar_path": args.calendar,
        "calendar_sha256": _sha(args.calendar),
        "lifecycle_path": args.lifecycle,
        "lifecycle_sha256": _sha(args.lifecycle),
        "coverage_path": args.coverage,
        "coverage_sha256": _sha(args.coverage),
        "lifecycle_equities_skipped": skipped,
        "windows_summary": {
            name: {key: len(value) if isinstance(value, list) else value
                   for key, value in window.items() if key in
                   ("scope_start", "scope_end", "years")}
            | {"verified_open": len(window["groups"]["verified_open"]),
               "unresolved": len(window["groups"]["unresolved"])}
            for name, window in windows.items()},
    })
    out = Path(args.output)
    if out.exists():
        parser.error("output already exists; choose a new report path")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print(json.dumps({"equities": report["equities"],
                      "with_blockers": report["equities_with_blockers"],
                      "output": str(out)}))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Join per-key gap inventory with lifecycle coverage and session calendar.

Read-only research join: each unresolved gap key is annotated with the
symbol's lifecycle evidence status, its position relative to the verified
trading start (pre_listing / within_verified_lifecycle / unverified), and
the certified session status of the gap date. Nothing is promoted; the
output prioritizes which gaps are lifecycle-bound vs calendar-bound.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from datetime import date
from pathlib import Path


def _day(value: str):
    return date.fromisoformat(value)


def lifecycle_state(valid_from: str, evidence_status: str, day: date) -> str:
    # evidence_status is verified_* for covered rows, 'unverified' otherwise.
    if not evidence_status.startswith("verified") or not valid_from:
        return "unverified_lifecycle"
    start = _day(valid_from)
    return "pre_listing" if day < start else "within_verified_lifecycle"


def join(gap_csv: Path, lifecycle_csv: Path, calendar_csv: Path, out_csv: Path):
    life = {}
    with lifecycle_csv.open(newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            life[r["symbol"]] = r
    sessions = {}
    with calendar_csv.open(newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            sessions[r["date"]] = r["status"]

    counts = Counter()
    fields = None
    with gap_csv.open(newline="", encoding="utf-8-sig") as fin, \
         out_csv.open("w", newline="") as fout:
        reader = csv.DictReader(fin)
        fields = reader.fieldnames + ["lifecycle_state", "valid_from",
                                      "lifecycle_evidence_status", "session_status"]
        writer = csv.DictWriter(fout, fieldnames=fields)
        writer.writeheader()
        for r in reader:
            sym, day_text = r["symbol"], r["trade_date"]
            lr = life.get(sym, {})
            day = _day(day_text)
            state = lifecycle_state(lr.get("valid_from", ""),
                                    lr.get("valid_from_evidence_status", ""), day)
            sess = sessions.get(day_text, "NOT_IN_CALENDAR")
            writer.writerow({**r, "lifecycle_state": state,
                             "valid_from": lr.get("valid_from", ""),
                             "lifecycle_evidence_status":
                                 lr.get("valid_from_evidence_status", ""),
                             "session_status": sess})
            counts[(state, sess)] += 1
    return {"rows": sum(counts.values()),
            "by_state_session": {f"{s}|{t}": c for (s, t), c in sorted(counts.items())}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--gaps", type=Path, required=True)
    p.add_argument("--lifecycle", type=Path, required=True)
    p.add_argument("--calendar", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(join(a.gaps, a.lifecycle, a.calendar, a.out), indent=2))


if __name__ == "__main__":
    main()

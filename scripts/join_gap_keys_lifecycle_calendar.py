#!/usr/bin/env python3
"""Read-only join of gap keys, verified lifecycle and session-calendar evidence.

The utility never changes its inputs or promotes records. Its output is
published create-only: an existing path is never overwritten.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path


def _day(value: str) -> date:
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError(f"date must use canonical YYYY-MM-DD format: {value!r}")
    return parsed


def lifecycle_state(valid_from: str, evidence_status: str, day: date) -> str:
    if not evidence_status.startswith("verified_") or not valid_from:
        return "unverified_lifecycle"
    start = _day(valid_from)
    return "pre_listing" if day < start else "within_verified_lifecycle"


def _read_unique(path: Path, key_fields: tuple[str, ...]) -> dict[tuple[str, ...], dict[str, str]]:
    result: dict[tuple[str, ...], dict[str, str]] = {}
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames or any(field not in reader.fieldnames for field in key_fields):
            raise ValueError(f"{path}: missing required columns {key_fields}")
        for row_number, row in enumerate(reader, start=2):
            key = tuple((row.get(field) or "").strip() for field in key_fields)
            if any(not value for value in key):
                raise ValueError(f"{path}: blank key at row {row_number}")
            if key in result:
                raise ValueError(f"{path}: duplicate key {key!r}")
            result[key] = row
    return result


def _publish_create_only(destination: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    parent = destination.parent
    if not parent.is_dir():
        raise FileNotFoundError(f"output directory does not exist: {parent}")
    fd, temporary = tempfile.mkstemp(prefix=".lifecycle-gap-join-", dir=parent)
    temp_path = Path(temporary)
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="raise")
            writer.writeheader()
            writer.writerows(rows)
            stream.flush()
            os.fsync(stream.fileno())
        # Same-directory hard-link is atomic and refuses an existing target.
        os.link(temp_path, destination)
        dir_fd = os.open(parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass


def join(gap_csv: Path, lifecycle_csv: Path, calendar_csv: Path, out_csv: Path):
    lifecycle = _read_unique(lifecycle_csv, ("symbol",))
    calendar = _read_unique(calendar_csv, ("date",))
    # Validate every supplied calendar key, not only dates that happen to join.
    for (calendar_date,) in calendar:
        _day(calendar_date)

    rows: list[dict[str, str]] = []
    counts: Counter[tuple[str, str]] = Counter()
    with gap_csv.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames or not {"symbol", "trade_date"} <= set(reader.fieldnames):
            raise ValueError(f"{gap_csv}: required columns symbol and trade_date are missing")
        derived_fields = [
            "lifecycle_state", "valid_from", "lifecycle_evidence_status", "session_status"
        ]
        collisions = set(reader.fieldnames) & set(derived_fields)
        if collisions:
            raise ValueError(f"{gap_csv}: input already contains derived output columns {sorted(collisions)}")
        fields = list(reader.fieldnames) + derived_fields
        seen_gaps: set[tuple[str, str]] = set()
        for row_number, row in enumerate(reader, start=2):
            symbol = (row.get("symbol") or "").strip()
            day_text = (row.get("trade_date") or "").strip()
            if not symbol or not day_text:
                raise ValueError(f"{gap_csv}: blank symbol/trade_date at row {row_number}")
            key = (symbol, day_text)
            if key in seen_gaps:
                raise ValueError(f"{gap_csv}: duplicate gap key {key!r}")
            seen_gaps.add(key)
            day = _day(day_text)
            life = lifecycle.get((symbol,), {})
            state = lifecycle_state(
                life.get("valid_from", ""),
                life.get("valid_from_evidence_status", ""),
                day,
            )
            session = calendar.get((day_text,), {}).get("status", "NOT_IN_CALENDAR")
            rows.append({
                **row,
                "lifecycle_state": state,
                "valid_from": life.get("valid_from", ""),
                "lifecycle_evidence_status": life.get("valid_from_evidence_status", ""),
                "session_status": session,
            })
            counts[(state, session)] += 1
    _publish_create_only(out_csv, fields, rows)
    return {
        "rows": len(rows),
        "by_state_session": {
            f"{state}|{session}": count
            for (state, session), count in sorted(counts.items())
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gaps", type=Path, required=True)
    parser.add_argument("--lifecycle", type=Path, required=True)
    parser.add_argument("--calendar", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(join(args.gaps, args.lifecycle, args.calendar, args.out), indent=2))


if __name__ == "__main__":
    main()

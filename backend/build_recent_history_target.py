#!/usr/bin/env python3
"""Select a recent 90–120-session acquisition window using explicit calendar evidence.

This tool never equates a dated source file or weekday with a verified NEPSE
trading session. Only calendar rows marked verified_open count toward the target.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import datetime, timezone
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
_CALENDAR_STATUSES = {"verified_open", "verified_closed"}
_CALENDAR_FIELDS = {"date", "status", "source_id", "evidence_uri", "raw_evidence_sha256", "retrieved_at_utc", "verified_at_utc", "published_at"}


def _canonical_date(value: Any, field: str) -> date:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be canonical YYYY-MM-DD")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{field} must be canonical YYYY-MM-DD") from None
    if parsed.isoformat() != value:
        raise ValueError(f"{field} must be canonical YYYY-MM-DD")
    return parsed


def _aware_timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a timezone-aware ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"{field} must be a timezone-aware ISO-8601 timestamp") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")
    return parsed


def load_calendar(path: str | Path) -> dict[date, dict[str, str]]:
    result: dict[date, dict[str, str]] = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = _CALENDAR_FIELDS - set(reader.fieldnames or [])
        if missing:
            raise ValueError("calendar missing columns: " + ", ".join(sorted(missing)))
        for line_no, row in enumerate(reader, 2):
            try:
                day = _canonical_date(row["date"], "calendar date")
                status = row["status"].strip()
                if status not in _CALENDAR_STATUSES:
                    raise ValueError("status must be verified_open or verified_closed")
                source_id = row["source_id"].strip()
                evidence_uri = row["evidence_uri"].strip()
                if not source_id or not evidence_uri:
                    raise ValueError("verified calendar rows require source_id and evidence_uri")
                digest = row["raw_evidence_sha256"].strip()
                if not _SHA256.fullmatch(digest):
                    raise ValueError("raw_evidence_sha256 must be a 64-character hex digest")
                retrieved = _aware_timestamp(row["retrieved_at_utc"], "retrieved_at_utc")
                verified = _aware_timestamp(row["verified_at_utc"], "verified_at_utc")
                if retrieved.utcoffset() != timezone.utc.utcoffset(retrieved):
                    raise ValueError("retrieved_at_utc must use UTC")
                if verified.utcoffset() != timezone.utc.utcoffset(verified):
                    raise ValueError("verified_at_utc must use UTC")
                if verified < retrieved:
                    raise ValueError("verified_at_utc cannot precede retrieved_at_utc")
                if row["published_at"].strip():
                    published = _aware_timestamp(row["published_at"], "published_at")
                    if published > retrieved:
                        raise ValueError("published_at cannot follow retrieved_at_utc")
                if day in result:
                    raise ValueError(f"duplicate calendar date {day}")
                result[day] = {key: (value or "").strip() for key, value in row.items()}
            except (KeyError, ValueError, AttributeError) as exc:
                raise ValueError(f"{path}:{line_no}: invalid calendar row: {exc}") from exc
    return result


def load_source_dates(paths: list[str | Path]) -> dict[date, dict[str, list[str]]]:
    result: dict[date, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    seen: set[tuple[str, str]] = set()
    for manifest in paths:
        with Path(manifest).open(encoding="utf-8") as handle:
            for line_no, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                    day = _canonical_date(row["date"], "source manifest date")
                    source = str(row.get("repo_id") or row.get("repository") or row.get("source_id") or row.get("source") or "").strip()
                    path = str(row["path"]).strip()
                    if not source or not path:
                        raise ValueError("source identifier and path are required")
                    key = (source, path)
                    if key in seen:
                        raise ValueError(f"duplicate source/path entry: {source}:{path}")
                    seen.add(key)
                    result[day][source].append(path)
                except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
                    raise ValueError(f"{manifest}:{line_no}: invalid manifest row: {exc}") from exc
    return result


def build_target(
    manifests: list[str | Path],
    calendar_path: str | Path,
    minimum_sessions: int = 90,
    target_sessions: int = 120,
) -> dict[str, Any]:
    if (type(minimum_sessions) is not int or type(target_sessions) is not int
            or minimum_sessions < 1 or target_sessions < minimum_sessions):
        raise ValueError("require integer 1 <= minimum_sessions <= target_sessions")
    calendar = load_calendar(calendar_path)
    source_dates = load_source_dates(manifests)
    verified_open = sorted(
        (day for day, row in calendar.items() if row["status"] == "verified_open"),
        reverse=True,
    )
    selected = verified_open[:target_sessions]
    selected_set = set(selected)
    rows = []
    for day in sorted(selected):
        by_source = source_dates.get(day, {})
        rows.append({
            "date": day.isoformat(),
            "calendar_evidence": calendar[day],
            "sources_present": sorted(by_source),
            "source_file_count": sum(len(v) for v in by_source.values()),
            "files": {source: sorted(paths) for source, paths in sorted(by_source.items())},
            "missing_from_sources": sorted({
                source for observed in source_dates.values() for source in observed
            } - set(by_source)),
        })
    all_observed_dates = sorted(source_dates)
    available_sources = sorted({source for by_source in source_dates.values() for source in by_source})
    recent_source_dates = []
    for day in all_observed_dates[-target_sessions:]:
        evidence = calendar.get(day)
        recent_source_dates.append({
            "date": day.isoformat(),
            "calendar_status": evidence["status"] if evidence else "unverified",
            "sources_present": sorted(source_dates[day]),
            "source_file_count": sum(len(paths) for paths in source_dates[day].values()),
        })
    return {
        "minimum_sessions": minimum_sessions,
        "target_sessions": target_sessions,
        "verified_open_sessions_available": len(verified_open),
        "verified_sessions_selected": len(selected),
        "minimum_target_met": len(selected) >= minimum_sessions,
        "preferred_target_met": len(selected) >= target_sessions,
        "selected_start_date": min(selected).isoformat() if selected else None,
        "selected_end_date": max(selected).isoformat() if selected else None,
        "source_manifest_date_count": len(all_observed_dates),
        "source_manifest_start_date": all_observed_dates[0].isoformat() if all_observed_dates else None,
        "source_manifest_end_date": all_observed_dates[-1].isoformat() if all_observed_dates else None,
        "sources": available_sources,
        "latest_source_dates_preview": recent_source_dates,
        "selected_sessions": rows,
        "interpretation": (
            "Only explicit verified_open calendar rows count. Source files on other dates "
            "are inventory evidence, not proof of trading sessions. Missing source files "
            "are reported and must be reconciled; they are never synthesized."
        ),
    }


def write_report_exclusive(output: str | Path, report: dict[str, Any]) -> None:
    """Write a report only to a new path; never follow or overwrite an existing path."""
    destination = Path(output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", action="append", required=True)
    parser.add_argument("--calendar", required=True)
    parser.add_argument("--minimum-sessions", type=int, default=90)
    parser.add_argument("--target-sessions", type=int, default=120)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = build_target(args.manifest, args.calendar, args.minimum_sessions, args.target_sessions)
    try:
        write_report_exclusive(args.output, report)
    except FileExistsError:
        parser.error("output already exists (including symlinks); choose a fresh destination")
    print(json.dumps({k: report[k] for k in (
        "verified_open_sessions_available", "verified_sessions_selected",
        "minimum_target_met", "preferred_target_met", "selected_start_date", "selected_end_date"
    )}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Build a deterministic, review-only row ledger from pinned candidates and validator evidence."""
from __future__ import annotations
import argparse, csv, hashlib, json
from datetime import date
from pathlib import Path

FIELDS = [
    "repository", "symbol", "previous_date", "current_date",
    "previous_csv_line", "current_csv_line", "calendar_day_gap",
    "source_file_sha256", "source_commit", "ohlc_geometry_status",
    "row_structure_status", "date_gap_status", "session_completeness_status",
    "final_disposition", "review_reasons", "canonical_promotion_allowed",
    "training_promotion_allowed", "raw_source_modified", "scope_status",
    "previous_calendar_status", "current_calendar_status", "project_session_gap",
    "session_join_classification", "source_occurrence_disposition",
    "previous_schedule_classification", "current_schedule_classification",
    "schedule_pair_disposition",
]

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def build(source: Path, output: Path, validator_report: Path, schedule_review: Path | None = None) -> dict:
    validator = json.loads(validator_report.read_text(encoding="utf-8"))
    input_digest = sha256(source)
    if validator.get("input_sha256") != input_digest:
        raise ValueError("validator report input SHA-256 does not match candidate CSV")
    schedule_by_date = {}
    if schedule_review is not None:
        with schedule_review.open(encoding="utf-8-sig", newline="") as stream:
            schedule_reader = csv.DictReader(stream)
            required_schedule = {"date", "schedule_classification", "independently_verified"}
            if not required_schedule.issubset(schedule_reader.fieldnames or []):
                raise ValueError("schedule review input missing required columns")
            for item in schedule_reader:
                day = item["date"].strip()
                if not day or day in schedule_by_date:
                    raise ValueError(f"missing or duplicate schedule-review date: {day!r}")
                if date.fromisoformat(day).isoformat() != day:
                    raise ValueError(f"noncanonical schedule-review date: {day!r}")
                label = item["schedule_classification"].strip()
                if label not in {"scheduled_open_evidence_required", "scheduled_non_session_evidence_required", "malformed_date_review"}:
                    raise ValueError(f"unsupported schedule-review classification: {label!r}")
                verified = item["independently_verified"].strip().lower()
                if verified not in {"true", "false"}:
                    raise ValueError(f"invalid independent-verification flag for {day}")
                schedule_by_date[day] = {"classification": label, "independently_verified": verified == "true"}
    rows = []
    seen_keys, seen_pairs = set(), set()
    with source.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = {"repository","commit_sha","path","file_sha256","symbol",
                    "previous_date","current_date","previous_csv_line","current_csv_line",
                    "calendar_day_gap","ohlc_bounds_valid"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"candidate input missing columns: {sorted(missing)}")
        for row in reader:
            key = (row["repository"], row["commit_sha"], row["path"],
                   row["previous_csv_line"], row["current_csv_line"])
            pair = (row["repository"], row["path"], row["previous_csv_line"], row["current_csv_line"])
            if key in seen_keys or pair in seen_pairs:
                raise ValueError(f"duplicate candidate occurrence: {key}")
            seen_keys.add(key); seen_pairs.add(pair)
            try:
                previous_line, current_line = int(row["previous_csv_line"]), int(row["current_csv_line"])
                if current_line != previous_line + 1:
                    raise ValueError(f"non-adjacent source lines: {key}")
                if len(row["commit_sha"]) != 40 or len(row["file_sha256"]) != 64:
                    raise ValueError(f"invalid source identity hash shape: {key}")
                if date.fromisoformat(row["previous_date"]).isoformat() != row["previous_date"]:
                    raise ValueError(f"noncanonical previous date: {key}")
                if date.fromisoformat(row["current_date"]).isoformat() != row["current_date"]:
                    raise ValueError(f"noncanonical current date: {key}")
                if row["current_date"] <= row["previous_date"]:
                    raise ValueError(f"non-increasing candidate dates: {key}")
            except (TypeError, ValueError) as exc:
                raise ValueError(f"candidate structural validation failed: {exc}") from exc
            try:
                gap = int(row["calendar_day_gap"])
            except (TypeError, ValueError):
                gap = None
            geometry_ok = row["ohlc_bounds_valid"].strip().lower() == "true"
            geometry = "PASS_CLEAN" if geometry_ok else "REVIEW_REQUIRED"
            gap_status = "NO_INTERVENING_CALENDAR_DATE" if gap == 1 else "REVIEW_REQUIRED"
            current_day = date.fromisoformat(row["current_date"])
            scope_status = (
                "in_scope_2015_plus" if current_day >= date(2015, 1, 1)
                else "pre_2015_legacy_review_only"
            )
            previous_calendar_status = row.get("previous_calendar_status", "").strip() or "not_available"
            current_calendar_status = row.get("current_calendar_status", "").strip() or "not_available"
            session_classification = row.get("session_join_classification", "").strip() or "calendar_join_not_present_in_input"
            raw_session_gap = row.get("project_session_gap", "").strip()
            try:
                project_session_gap = int(raw_session_gap) if raw_session_gap else ""
            except ValueError:
                raise ValueError(f"invalid project_session_gap for source occurrence: {key}")
            session_status_by_class = {
                "adjacent_project_sessions_review": "adjacent_project_open_sessions_review_only",
                "intervening_project_sessions_missing_from_source_review": "intervening_project_sessions_require_source_reconciliation",
                "non_increasing_or_duplicate_session_order_review": "calendar_session_order_conflict_review",
                "explicit_closure_date_conflict_review": "explicit_closure_date_conflict_review",
                "date_not_in_project_calendar_review": "date_missing_from_project_calendar_evidence_required",
                "malformed_candidate_date_review": "malformed_calendar_date_review",
            }
            session_status = session_status_by_class.get(
                session_classification, "calendar_join_unavailable_review"
            )
            previous_schedule = schedule_by_date.get(row["previous_date"], {}).get("classification", "not_applicable")
            current_schedule = schedule_by_date.get(row["current_date"], {}).get("classification", "not_applicable")
            missing_schedule = [
                label for label, status in (
                    (previous_schedule, previous_calendar_status),
                    (current_schedule, current_calendar_status),
                ) if status == "not_listed"
            ]
            if session_classification == "date_not_in_project_calendar_review":
                if "scheduled_open_evidence_required" in missing_schedule:
                    schedule_pair_disposition = "EXPECTED_OPEN_DATE_PRIMARY_SOURCE_REQUIRED"
                elif missing_schedule and all(x == "scheduled_non_session_evidence_required" for x in missing_schedule):
                    schedule_pair_disposition = "EXPECTED_NON_SESSION_DATE_NOT_EXCHANGE_VERIFIED"
                elif "malformed_date_review" in missing_schedule:
                    schedule_pair_disposition = "MALFORMED_DATE_REVIEW"
                else:
                    schedule_pair_disposition = "SCHEDULE_EVIDENCE_MISSING"
            else:
                schedule_pair_disposition = "NOT_APPLICABLE"
            disposition_by_class = {
                "adjacent_project_sessions_review": "REPEATED_CANDLE_REVIEW_ONLY",
                "intervening_project_sessions_missing_from_source_review": "MISSING_PROJECT_SESSIONS_REVIEW",
                "non_increasing_or_duplicate_session_order_review": "SESSION_ORDER_CONFLICT_REVIEW",
                "explicit_closure_date_conflict_review": "EXPLICIT_CLOSURE_CONFLICT_REVIEW",
                "date_not_in_project_calendar_review": "CALENDAR_DATE_EVIDENCE_REQUIRED",
                "malformed_candidate_date_review": "MALFORMED_DATE_REVIEW",
            }
            source_disposition = (
                "INVALID_OHLC_QUARANTINED" if not geometry_ok
                else disposition_by_class.get(
                    session_classification, "CALENDAR_JOIN_UNAVAILABLE_REVIEW"
                )
            )
            reasons = []
            if not geometry_ok:
                reasons.append("invalid_ohlc_geometry")
            if gap != 1:
                reasons.append("calendar_day_gap_requires_session_calendar_join")
            if session_classification == "intervening_project_sessions_missing_from_source_review":
                reasons.append("intervening_project_sessions_require_source_row_reconciliation")
            elif session_classification == "explicit_closure_date_conflict_review":
                reasons.append("candidate_touches_explicit_closure_date")
            elif session_classification == "date_not_in_project_calendar_review":
                reasons.append("candidate_date_absent_from_project_calendar")
            elif session_classification == "calendar_join_not_present_in_input":
                reasons.append("calendar_join_not_present_in_input_artifact")
            else:
                reasons.append("full_source_session_and_duplicate_date_review_pending")
            # Schedule evidence supplements the calendar-join reason.
            if schedule_pair_disposition == "EXPECTED_OPEN_DATE_PRIMARY_SOURCE_REQUIRED":
                reasons.append("expected_open_schedule_date_requires_exchange_or_primary_source_evidence")
            elif schedule_pair_disposition == "EXPECTED_NON_SESSION_DATE_NOT_EXCHANGE_VERIFIED":
                reasons.append("expected_non_session_schedule_only_not_verified_exchange_closure")
            elif schedule_pair_disposition == "MALFORMED_DATE_REVIEW":
                reasons.append("malformed_candidate_date_requires_manual_reconciliation")
            rows.append({
                "repository": row["repository"], "symbol": row["symbol"],
                "previous_date": row["previous_date"], "current_date": row["current_date"],
                "previous_csv_line": previous_line, "current_csv_line": current_line,
                "calendar_day_gap": gap if gap is not None else "",
                "source_file_sha256": row["file_sha256"], "source_commit": row["commit_sha"],
                "ohlc_geometry_status": geometry, "row_structure_status": "PASS_CLEAN",
                "date_gap_status": gap_status, "session_completeness_status": session_status,
                "final_disposition": "REVIEW_REQUIRED", "review_reasons": ";".join(reasons),
                "scope_status": scope_status,
                "previous_calendar_status": previous_calendar_status,
                "current_calendar_status": current_calendar_status,
                "project_session_gap": project_session_gap,
                "session_join_classification": session_classification,
                "source_occurrence_disposition": source_disposition,
                "previous_schedule_classification": previous_schedule,
                "current_schedule_classification": current_schedule,
                "schedule_pair_disposition": schedule_pair_disposition,
                "canonical_promotion_allowed": False, "training_promotion_allowed": False,
                "raw_source_modified": False,
            })
    invalid_geometry = sum(r["ohlc_geometry_status"] != "PASS_CLEAN" for r in rows)
    finding_counts = validator.get("finding_counts") or {}
    unexpected_findings = {k: v for k, v in finding_counts.items() if k != "INVALID_OHLC_BOUNDS" and v}
    if unexpected_findings:
        raise ValueError(f"validator reported unexpected structural findings: {unexpected_findings}")
    if validator.get("candidate_rows") != len(rows):
        raise ValueError("validator candidate row count does not match publisher input")
    if validator.get("unique_source_occurrences") != len(rows):
        raise ValueError("validator source-occurrence count does not match publisher input")
    if validator.get("structural_findings") != invalid_geometry:
        raise ValueError("validator finding total does not reconcile to invalid OHLC geometry")
    if finding_counts.get("INVALID_OHLC_BOUNDS", 0) != invalid_geometry:
        raise ValueError("validator invalid-OHLC finding count does not reconcile")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    counts = {
        "candidate_rows": len(rows),
        "invalid_ohlc_geometry": invalid_geometry,
        "multi_day_or_unparseable_date_gap": sum(r["date_gap_status"] != "NO_INTERVENING_CALENDAR_DATE" for r in rows),
        "row_structure_pass": sum(r["row_structure_status"] == "PASS_CLEAN" for r in rows),
        "final_review_required": sum(r["final_disposition"] == "REVIEW_REQUIRED" for r in rows),
        "in_scope_2015_plus_rows": sum(r["scope_status"] == "in_scope_2015_plus" for r in rows),
        "pre_2015_legacy_review_only_rows": sum(r["scope_status"] == "pre_2015_legacy_review_only" for r in rows),
        "session_join_classification_counts": {
            label: sum(r["session_join_classification"] == label for r in rows)
            for label in sorted({r["session_join_classification"] for r in rows})
        },
        "source_occurrence_disposition_counts": {
            label: sum(r["source_occurrence_disposition"] == label for r in rows)
            for label in sorted({r["source_occurrence_disposition"] for r in rows})
        },
        "schedule_pair_disposition_counts": {
            label: sum(r["schedule_pair_disposition"] == label for r in rows)
            for label in sorted({r["schedule_pair_disposition"] for r in rows})
        },
        "unique_source_occurrences": len(seen_keys),
        "validator_input_sha256": validator["input_sha256"],
        "validator_structural_findings": validator["structural_findings"],
        "canonical_promotion_allowed": False,
        "training_promotion_allowed": False,
        "source_rows_modified": False,
    }
    return {
        "schema_version": "1.1",
        "input_file": str(source),
        "input_sha256": input_digest,
        "validator_report_file": str(validator_report),
        "validator_report_sha256": sha256(validator_report),
        "output_file": str(output),
        "output_sha256": sha256(output),
        "output_bytes": output.stat().st_size,
        "counts": counts,
        "ordering": "preserved from deterministic pinned-source extractor",
        "review_status": "review_only_not_invalid",
        "limitations": [
            "Candidate structural checks do not establish full-source session completeness.",
            "Project calendar is a research baseline, not NEPSE certification.",
            "No source OHLCV row is modified, repaired, deleted, or promoted.",
        ],
    }

def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--validator-report", type=Path, required=True)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--schedule-review", type=Path)
    a = p.parse_args()
    manifest = build(a.input, a.output, a.validator_report, a.schedule_review)
    a.manifest.parent.mkdir(parents=True, exist_ok=True)
    a.manifest.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Build a hash-bound, read-only rolling historical eligibility review.

This is an operator-facing consumer of scoped_historical_eligibility. A clean
result is only a candidate for independent review; it never authorizes replay,
backtesting, canonical promotion, training, or production recommendations.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

from app.scoped_historical_eligibility import review_scoped_history
from app.session_calendar import load_calendar_bytes

SCHEMA_VERSION = 1


def _read_json(path: Path, label: str) -> tuple[dict, bytes]:
    raw = path.read_bytes()
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label}_must_be_utf8_json") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"{label}_schema_version_must_be_{SCHEMA_VERSION}")
    return payload, raw


def _input_manifest(path: Path, raw: bytes) -> dict:
    return {
        "path": str(path),
        "byte_count": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def _parse_warmup_start(value: str | None) -> date | None:
    if value is None:
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("warmup_start_must_be_iso_date") from exc
    if parsed.isoformat() != value:
        raise ValueError("warmup_start_must_be_canonical_iso_date")
    return parsed


def build_review_report(
    *,
    calendar_path: str | Path,
    records_path: str | Path,
    lifecycle_path: str | Path,
    symbol: str,
    available_as_of: str,
    years: int | None = 3,
    warmup_start: date | None = None,
    required_warmup_sessions: int = 200,
    minimum_sessions: int = 120,
) -> dict:
    """Evaluate one symbol using exact, hash-bound inputs without modifying them."""
    symbol = symbol.strip().upper() if isinstance(symbol, str) else ""
    if not symbol or symbol != symbol.strip():
        raise ValueError("invalid_symbol")
    if years is not None and (type(years) is not int or years not in (3, 5)):
        raise ValueError("years_must_be_3_5_or_none_for_2015_onward")
    if type(required_warmup_sessions) is not int or required_warmup_sessions < 0:
        raise ValueError("invalid_required_warmup_sessions")
    if type(minimum_sessions) is not int or minimum_sessions < 1:
        raise ValueError("invalid_minimum_sessions")

    calendar_file = Path(calendar_path)
    records_file = Path(records_path)
    lifecycle_file = Path(lifecycle_path)
    resolved_inputs = [item.resolve() for item in (calendar_file, records_file, lifecycle_file)]
    if len(set(resolved_inputs)) != 3:
        raise ValueError("input_paths_must_be_distinct")

    calendar_raw = calendar_file.read_bytes()
    # Parse the exact immutable bytes that are hashed into the report. The
    # path is not reopened for parsing, so replace/restore races cannot make
    # the report describe different bytes from those actually reviewed.
    calendar = load_calendar_bytes(calendar_raw)

    records_payload, records_raw = _read_json(records_file, "records")
    lifecycle_payload, lifecycle_raw = _read_json(lifecycle_file, "lifecycle")
    if records_payload.get("symbol") != symbol:
        raise ValueError("records_symbol_mismatch")
    if lifecycle_payload.get("symbol") != symbol:
        raise ValueError("lifecycle_symbol_mismatch")
    records = records_payload.get("records")
    lifecycle = lifecycle_payload.get("lifecycle")
    if not isinstance(records, list) or not all(isinstance(row, dict) for row in records):
        raise ValueError("records_must_be_a_list_of_objects")
    if not isinstance(lifecycle, dict):
        raise ValueError("lifecycle_must_be_an_object")

    review = review_scoped_history(
        records,
        calendar=calendar,
        symbol=symbol,
        lifecycle=lifecycle,
        available_as_of=available_as_of,
        years=years,
        warmup_start=warmup_start,
        required_warmup_sessions=required_warmup_sessions,
        minimum_sessions=minimum_sessions,
    )
    segment = review.get("segment_review")
    if isinstance(segment, dict):
        # The scoped CLI is review-only. Neutralize the nested grant emitted
        # by the lower-level eligibility manifest and rebind its hash.
        segment = dict(segment)
        segment["exploratory_replay_allowed"] = False
        segment.pop("manifest_sha256", None)
        canonical_segment = json.dumps(
            segment, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        segment["manifest_sha256"] = hashlib.sha256(
            canonical_segment
        ).hexdigest()
        review = {**review, "segment_review": segment}
    return {
        "schema_version": SCHEMA_VERSION,
        "symbol": symbol,
        "available_as_of": available_as_of,
        "scope_policy": {
            "years": years,
            "extended_start": "2015-01-01" if years is None else None,
            "warmup_start": warmup_start.isoformat() if warmup_start else None,
            "required_warmup_sessions": required_warmup_sessions,
            "minimum_sessions": minimum_sessions,
        },
        "inputs": {
            "calendar": _input_manifest(calendar_file, calendar_raw),
            "records": _input_manifest(records_file, records_raw),
            "lifecycle": _input_manifest(lifecycle_file, lifecycle_raw),
        },
        "decision": "READY_FOR_INDEPENDENT_REVIEW" if review["review_candidate"] else "BLOCKED",
        "review": review,
        "authorization": {
            "exploratory_replay_allowed": False,
            "approved_backtest": False,
            "canonical_promotion_allowed": False,
            "training_allowed": False,
            "production_recommendations_enabled": False,
        },
        "raw_inputs_modified": False,
        "history_spliced": False,
    }


def write_review_report(report: dict, output_path: str | Path, input_paths: list[str | Path]) -> Path:
    output = Path(output_path)
    resolved_output = output.resolve()
    if resolved_output in {Path(item).resolve() for item in input_paths}:
        raise ValueError("output_must_not_overwrite_an_input")
    output.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    # Exclusive creation prevents an operator rerun from overwriting prior evidence.
    with output.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(encoded)
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calendar", required=True, type=Path)
    parser.add_argument("--records", required=True, type=Path,
                        help="JSON object: schema_version=1, symbol, records")
    parser.add_argument("--lifecycle", required=True, type=Path,
                        help="JSON object: schema_version=1, symbol, lifecycle")
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--as-of", required=True,
                        help="Timezone-aware ISO-8601 evidence cutoff")
    parser.add_argument("--years", choices=("3", "5", "extended"), default="3")
    parser.add_argument("--warmup-start")
    parser.add_argument("--required-warmup-sessions", type=int, default=200)
    parser.add_argument("--minimum-sessions", type=int, default=120)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)

    try:
        years = None if args.years == "extended" else int(args.years)
        report = build_review_report(
            calendar_path=args.calendar,
            records_path=args.records,
            lifecycle_path=args.lifecycle,
            symbol=args.symbol,
            available_as_of=args.as_of,
            years=years,
            warmup_start=_parse_warmup_start(args.warmup_start),
            required_warmup_sessions=args.required_warmup_sessions,
            minimum_sessions=args.minimum_sessions,
        )
        output = write_review_report(
            report, args.output, [args.calendar, args.records, args.lifecycle]
        )
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"review_failed: {exc}", file=sys.stderr)
        return 2

    print(json.dumps({
        "output": str(output),
        "decision": report["decision"],
        "blocker_count": len(report["review"]["blockers"]),
        "canonical_promotion_allowed": False,
        "training_allowed": False,
        "production_recommendations_enabled": False,
    }, sort_keys=True))
    return 0 if report["review"]["review_candidate"] else 2


if __name__ == "__main__":
    raise SystemExit(main())

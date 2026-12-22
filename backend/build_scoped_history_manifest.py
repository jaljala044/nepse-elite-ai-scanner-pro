#!/usr/bin/env python3
"""Build a deterministic, fail-closed per-security scoped-history manifest.

The report is diagnostic only. It does not admit OHLCV, approve backtests,
authorize training, promote canonical history, or enable production/BUY.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from app.historical_scope import ARCHIVE_START, EXCHANGE_ZONE
from app.recovered_session_review import build_recovered_session_review
from app.scoped_history_api import (
    InvalidScopedCutoff,
    ScopedEvidenceUnavailable,
    evaluate_scoped_history,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_UNIVERSE = ROOT / "data/reference/nepse_active_equity_manifest_2026-11-26.csv"
RETAINED_START = "2015-01-01"
REQUIRED_WARMUP_SESSIONS = 200
MINIMUM_IN_WINDOW_SESSIONS = 120
UNIVERSE_FIELDS = {"symbol", "security_id", "instrument_type", "status", "observed_on"}


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _read_universe(path: Path) -> tuple[list[dict], str, str]:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text, newline=""))
        fieldnames = list(reader.fieldnames or ())
        if len(fieldnames) != len(set(fieldnames)):
            raise ValueError("universe_manifest_duplicate_headers")
        headers = set(fieldnames)
        if not UNIVERSE_FIELDS <= headers:
            raise ValueError("universe_manifest_missing_required_fields")
        rows = []
        snapshot_dates = set()
        seen_symbols, seen_ids = set(), set()
        for line, row in enumerate(reader, 2):
            symbol = (row.get("symbol") or "").strip().upper()
            security_id = (row.get("security_id") or "").strip()
            instrument_type = (row.get("instrument_type") or "").strip().lower()
            status = (row.get("status") or "").strip().lower()
            if instrument_type != "equity" or status != "active":
                continue
            observed_on = (row.get("observed_on") or "").strip()
            try:
                parsed_observed_on = datetime.strptime(observed_on, "%Y-%m-%d")
            except ValueError as exc:
                raise ValueError(f"universe_snapshot_date_invalid_line_{line}") from exc
            if parsed_observed_on.strftime("%Y-%m-%d") != observed_on:
                raise ValueError(f"universe_snapshot_date_invalid_line_{line}")
            snapshot_dates.add(observed_on)
            if not symbol or not security_id.isdigit():
                raise ValueError(f"universe_identity_invalid_line_{line}")
            if symbol in seen_symbols or security_id in seen_ids:
                raise ValueError(f"universe_duplicate_identity_line_{line}")
            seen_symbols.add(symbol)
            seen_ids.add(security_id)
            rows.append({"symbol": symbol, "security_id": security_id})
    except (UnicodeDecodeError, csv.Error) as exc:
        raise ValueError("universe_manifest_invalid") from exc
    if not rows:
        raise ValueError("universe_manifest_has_no_active_equities")
    if len(snapshot_dates) != 1:
        raise ValueError("universe_manifest_snapshot_date_inconsistent")
    rows.sort(key=lambda item: (item["symbol"], item["security_id"]))
    return rows, _sha256(raw), next(iter(snapshot_dates))


def _segment_projection(review: dict | None) -> dict | None:
    if not isinstance(review, dict):
        return None
    segment = review.get("segment_review")
    if not isinstance(segment, dict):
        return None
    rows = []
    counts = Counter()
    for row in segment.get("rows", []):
        if not isinstance(row, dict):
            continue
        classification = str(row.get("classification") or "unknown")
        counts[classification] += 1
        rows.append({
            "session_date": row.get("session_date"),
            "classification": classification,
            "reasons": sorted(str(reason) for reason in row.get("reasons", [])),
        })
    return {
        "status": "review_only",
        "classification_counts": dict(sorted(counts.items())),
        "rows": rows,
        "blockers": sorted(str(item) for item in segment.get("blockers", [])),
    }


def build_manifest(
    universe_path: Path,
    available_as_of: str,
    years: int,
    evaluator: Callable = evaluate_scoped_history,
    *, include_recovered_session_review: bool = False,
) -> dict:
    if years not in (3, 5):
        raise ValueError("years_must_be_3_or_5")
    try:
        cutoff = datetime.fromisoformat(available_as_of.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise InvalidScopedCutoff("available_as_of_must_be_timezone_aware") from exc
    if cutoff.tzinfo is None or cutoff.utcoffset() is None:
        raise InvalidScopedCutoff("available_as_of_must_be_timezone_aware")

    if cutoff.astimezone(timezone.utc) > datetime.now(timezone.utc):
        raise InvalidScopedCutoff("available_as_of_cannot_be_in_future")
    if cutoff.astimezone(EXCHANGE_ZONE).date() < ARCHIVE_START:
        raise InvalidScopedCutoff("available_as_of_predates_retained_scope")

    universe, universe_sha, universe_snapshot_date = _read_universe(universe_path)
    snapshot_date = datetime.strptime(universe_snapshot_date, "%Y-%m-%d").date()
    cutoff_exchange_date = cutoff.astimezone(EXCHANGE_ZONE).date()
    if snapshot_date > cutoff_exchange_date:
        raise ValueError("universe_snapshot_date_after_available_as_of")
    records = []
    for security in universe:
        symbol = security["symbol"]
        try:
            result = evaluator(symbol, available_as_of, years)
            blockers = sorted(set(str(item) for item in result.get("blockers", [])))
            evaluated_security_id = result.get("security_id")
            if result.get("symbol") != symbol:
                blockers = sorted(set(blockers + ["evaluated_security_identity_mismatch"]))
            elif evaluated_security_id is None or evaluated_security_id == "":
                blockers = sorted(set(blockers + ["evaluated_security_identity_unavailable"]))
            elif (not isinstance(evaluated_security_id, (str, int))
                    or str(evaluated_security_id) != security["security_id"]):
                blockers = sorted(set(blockers + ["evaluated_security_identity_mismatch"]))
            evaluated_symbol = result.get("symbol")
            evaluated_security_id = result.get("security_id")
            identity_matches = (
                evaluated_symbol == symbol
                and isinstance(evaluated_security_id, (str, int))
                and not isinstance(evaluated_security_id, bool)
                and str(evaluated_security_id) == security["security_id"]
            )
            status = result.get("status", "blocked")
            if (not identity_matches
                    or status != "eligible_for_independent_review"
                    or result.get("review_candidate") is not True
                    or blockers):
                status = "blocked"
            # Never attach diagnostics or evidence hashes to a different
            # universe identity. A blocked identity conflict is not evidence
            # about the requested security.
            review = result.get("review") if identity_matches else None
            records.append({
                **security,
                "status": status,
                "review_candidate": status == "eligible_for_independent_review",
                "blockers": blockers,
                "scope": result.get("scope") if identity_matches else None,
                "coverage": result.get("coverage") if identity_matches else None,
                "evidence_sha256": result.get("evidence_sha256") if identity_matches else None,
                "segment": _segment_projection(review),
            })
        except InvalidScopedCutoff:
            raise
        except ScopedEvidenceUnavailable:
            records.append({
                **security,
                "status": "blocked",
                "review_candidate": False,
                "blockers": ["scoped_history_evidence_unavailable"],
                "scope": None,
                "coverage": None,
                "evidence_sha256": None,
                "segment": None,
            })

    eligible = sum(row["review_candidate"] for row in records)
    manifest = {
        "schema_version": 1,
        "available_as_of": cutoff.isoformat(),
        "years": years,
        "retained_start": RETAINED_START,
        "policy": {
            "required_pre_window_traded_warmup_sessions": REQUIRED_WARMUP_SESSIONS,
            "minimum_in_window_traded_sessions": MINIMUM_IN_WINDOW_SESSIONS,
            "segment_status": "review_only",
        },
        "universe": {
            "path": str(universe_path.relative_to(ROOT)) if universe_path.is_relative_to(ROOT) else universe_path.name,
            "sha256": universe_sha,
            "active_equity_count": len(universe),
            "snapshot_date": universe_snapshot_date,
        },
        "summary": {
            "total": len(records),
            "eligible_for_independent_review": eligible,
            "blocked": len(records) - eligible,
        },
        "promotion": {
            "approved_backtest": False,
            "canonical_promotion_allowed": False,
            "training_allowed": False,
            "production_eligible": False,
            "buy_authorized": False,
            "decision": "NO_TRADE",
        },
        "records": records,
    }
    if include_recovered_session_review:
        # Deliberately separate from the evaluator and per-security eligibility.
        manifest["recovered_session_review"] = build_recovered_session_review(
            ROOT / "data/reference/nepse_session_calendar.csv", available_as_of, years)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--universe", type=Path, default=DEFAULT_UNIVERSE)
    parser.add_argument("--available-as-of", required=True,
                        help="Timezone-aware ISO-8601 cutoff; never inferred from machine time.")
    parser.add_argument("--years", type=int, choices=(3, 5), default=3)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--include-recovered-session-review", action="store_true",
                        help="Attach review-only recovery candidates; never counts toward eligibility.")
    args = parser.parse_args()
    manifest = build_manifest(
        args.universe, args.available_as_of, args.years,
        include_recovered_session_review=args.include_recovered_session_review)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(manifest["summary"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

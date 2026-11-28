#!/usr/bin/env python3
"""Adjudicate equity lifecycle first-trade dates against Chukul first-bar evidence.

Joins three immutable evidence sets:

- NEPSE official security-classification capture (``listingDate`` /
  ``tradingStartDate`` per security),
- Chukul unadjusted daily-history capture (per-symbol raw JSON),
- the equity lifecycle coverage register.

For every coverage row it emits an adjudication class. Only rows where the
Chukul first positive-volume bar date exactly equals the official
``tradingStartDate`` (and the official listing/trading gap is a fresh-listing
pattern) are promoted, and only with ``--apply``. Everything else stays
``unverified``; conflicts are reported, never auto-resolved.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

NPT = timezone(timedelta(hours=5, minutes=45))
CHUKUL_COVERAGE_BOUNDARY = date(2012, 1, 1)
MAX_LISTING_GAP_DAYS = 45
MIGRATION_ARTIFACT_END = date(2008, 1, 1)
CLASSIFICATION_EVIDENCE_URI = "https://nepalstock.com.np/api/nots/security/classification"
CLASSIFICATION_RAW_PATH = "data/evidence/raw/nepse/security-classification/2026-11-28"
CHUKUL_RAW_PATH = "data/evidence/raw/chukul/historydata/2026-11-29"

COVERAGE_FIELDS = [
    "security_id", "symbol", "instrument_type", "valid_from", "valid_to",
    "target_in_scope", "valid_from_evidence_status", "valid_from_evidence_uri",
    "valid_from_evidence_note",
]
EVENT_FIELDS = [
    "event_id", "security_id", "symbol", "event_type", "event_date",
    "evidence_tier", "source_url", "source_label", "review_status", "notes",
]


def _as_date(value: object) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _chukul_bar_dates(payload: object) -> tuple[list[str], list[float]]:
    """Return (NPT bar dates, volumes) from a Chukul historydata payload."""
    if not isinstance(payload, dict):
        return [], []
    times = payload.get("t")
    vols = payload.get("vol")
    if not isinstance(times, list):
        return [], []
    if not isinstance(vols, list):
        vols = [0.0] * len(times)
    dates = []
    for ts in times:
        if not isinstance(ts, (int, float)):
            dates.append(None)
            continue
        dates.append(datetime.fromtimestamp(ts, tz=NPT).date().isoformat())
    return dates, [float(v) if isinstance(v, (int, float)) else 0.0 for v in vols]


def _first_positive_volume_date(dates: list[str | None], vols: list[float]) -> str | None:
    # Chukul arrays are newest-first; the first executed trade is the earliest
    # bar with positive volume.
    best: str | None = None
    for d, v in zip(dates, vols):
        if d is not None and v > 0 and (best is None or d < best):
            best = d
    return best


def _load_chukul_first_dates(chukul_dir: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    symbols_dir = chukul_dir / "symbols"
    if not symbols_dir.is_dir():
        return out
    for path in sorted(symbols_dir.glob("*.json")):
        symbol = path.stem
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            out[symbol] = {"error": "unparseable_payload"}
            continue
        dates, vols = _chukul_bar_dates(payload)
        valid = [d for d in dates if d]
        out[symbol] = {
            "first_bar_date": min(valid) if valid else None,
            "last_bar_date": max(valid) if valid else None,
            "first_positive_volume_date": _first_positive_volume_date(dates, vols),
            "bar_count": len([d for d in dates if d]),
            "response_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    return out


def adjudicate(coverage_path: Path, classification_path: Path,
               chukul_dir: Path) -> tuple[list[dict], list[dict]]:
    with coverage_path.open(encoding="utf-8-sig", newline="") as stream:
        coverage = [{k: (v or "").strip() for k, v in row.items()}
                    for row in csv.DictReader(stream)]
    classification = {
        row["symbol"]: row
        for row in json.loads(classification_path.read_text(encoding="utf-8"))
        if row.get("symbol")
    }
    chukul = _load_chukul_first_dates(chukul_dir)

    adjudicated: list[dict] = []
    promotions: list[dict] = []
    for row in coverage:
        symbol = row["symbol"]
        cls = classification.get(symbol, {})
        chu = chukul.get(symbol, {})
        trading_start = _as_date(cls.get("tradingStartDate"))
        listing_date = _as_date(cls.get("listingDate"))
        chukul_first = _as_date(chu.get("first_positive_volume_date"))
        chukul_any = _as_date(chu.get("first_bar_date"))

        listing_gap = (trading_start - listing_date).days if trading_start and listing_date else None
        if not trading_start or not chukul_first:
            verdict = "insufficient_evidence"
        elif chukul_first == trading_start:
            verdict = "exact_match"
        elif chukul_first < trading_start:
            verdict = "chukul_history_predates_trading_start"
        elif trading_start < CHUKUL_COVERAGE_BOUNDARY:
            verdict = "later_but_trading_start_predates_chukul_coverage"
        else:
            verdict = "later_within_chukul_coverage"

        promote = (
            row["valid_from_evidence_status"] == "unverified"
            and verdict == "exact_match"
            and trading_start >= MIGRATION_ARTIFACT_END
            and listing_gap is not None and 0 <= listing_gap <= MAX_LISTING_GAP_DAYS
        )
        record = {
            "symbol": symbol,
            "security_id": row["security_id"],
            "register_status": row["valid_from_evidence_status"],
            "register_valid_from": row["valid_from"],
            "official_listing_date": str(listing_date) if listing_date else "",
            "official_trading_start_date": str(trading_start) if trading_start else "",
            "listing_gap_days": listing_gap if listing_gap is not None else "",
            "chukul_first_bar_date": str(chukul_any) if chukul_any else "",
            "chukul_first_positive_volume_date": str(chukul_first) if chukul_first else "",
            "chukul_bar_count": chu.get("bar_count", ""),
            "chukul_response_sha256": chu.get("response_sha256", ""),
            "adjudication": verdict,
            "promotion_candidate": "yes" if promote else "no",
        }
        adjudicated.append(record)
        if promote:
            promotions.append(record)
    return adjudicated, promotions


def apply_promotions(coverage_path: Path, events_path: Path,
                     promotions: list[dict]) -> None:
    # Coverage CSV convention: unquoted header line, CRLF-free LF endings,
    # every data field double-quoted (QUOTE_ALL).
    raw_lines = coverage_path.read_text(encoding="utf-8-sig").splitlines()
    header_line = raw_lines[0]
    with coverage_path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames or COVERAGE_FIELDS
        rows = list(reader)
    for row in rows:
        match = next((p for p in promotions if p["symbol"] == row["symbol"]), None)
        if match is None:
            continue
        row["valid_from"] = match["official_trading_start_date"]
        row["valid_from_evidence_status"] = "verified_primary_notice"
        row["valid_from_evidence_uri"] = CLASSIFICATION_EVIDENCE_URI
        row["valid_from_evidence_note"] = (
            f"Official NEPSE security-classification API reports listingDate "
            f"{match['official_listing_date']} and tradingStartDate "
            f"{match['official_trading_start_date']} for security id "
            f"{match['security_id']} (raw capture {CLASSIFICATION_RAW_PATH}). "
            f"Independent Chukul unadjusted-history capture "
            f"({CHUKUL_RAW_PATH}/symbols/{match['symbol']}.json, sha256 "
            f"{match['chukul_response_sha256'][:16]}…) shows first positive-volume "
            f"bar on the same date across {match['chukul_bar_count']} bars; "
            f"listing/trading gap {match['listing_gap_days']}d is a fresh-listing "
            f"pattern outside the 2007 migration-artifact window. Primary exchange "
            f"reference date corroborated by independent secondary archive."
        )

    existing = set()
    with events_path.open(encoding="utf-8-sig", newline="") as stream:
        for r in csv.DictReader(stream):
            existing.add((r["symbol"], r["event_type"], r["event_date"]))
    import io
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=EVENT_FIELDS, lineterminator="\n")
    appended = 0
    for p in promotions:
        event_date = p["official_trading_start_date"]
        compact = event_date.replace("-", "")
        key = (p["symbol"], "first_executed_trade", event_date)
        if key in existing:
            continue
        writer.writerow({
            "event_id": f"EVT-{p['symbol']}-{compact}",
            "security_id": p["security_id"],
            "symbol": p["symbol"],
            "event_type": "first_executed_trade",
            "event_date": event_date,
            "evidence_tier": "primary_nepse_notice",
            "source_url": CLASSIFICATION_EVIDENCE_URI,
            "source_label": "NEPSE official security-classification API",
            "review_status": "primary_notice_verified",
            "notes": (
                f"Official NEPSE classification API tradingStartDate "
                f"{event_date} (listingDate {p['official_listing_date']}, security id "
                f"{p['security_id']}); corroborated by Chukul unadjusted-history "
                f"first positive-volume bar on the same date "
                f"(raw {CHUKUL_RAW_PATH}/symbols/{p['symbol']}.json)."
            ),
        })
        appended += 1

    # Coverage: preserve the original unquoted header line verbatim.
    cov_buf = io.StringIO()
    cov_buf.write(header_line + "\n")
    cov_writer = csv.DictWriter(cov_buf, fieldnames=fields,
                                quoting=csv.QUOTE_ALL, lineterminator="\n")
    cov_writer.writerows(rows)
    coverage_path.write_text(cov_buf.getvalue(), encoding="utf-8")

    # Events: append-only so existing quoting style is untouched.
    if appended:
        with events_path.open("a", encoding="utf-8", newline="") as stream:
            stream.write(buf.getvalue())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coverage", type=Path, required=True)
    parser.add_argument("--classification", type=Path, required=True)
    parser.add_argument("--chukul-dir", type=Path, required=True)
    parser.add_argument("--events", type=Path, default=None)
    parser.add_argument("--report-out", type=Path, default=None)
    parser.add_argument("--apply", action="store_true",
                        help="write promotions into coverage CSV and append ledger events")
    args = parser.parse_args()

    adjudicated, promotions = adjudicate(
        args.coverage, args.classification, args.chukul_dir)

    if args.report_out:
        args.report_out.parent.mkdir(parents=True, exist_ok=True)
        with args.report_out.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(adjudicated[0].keys()))
            writer.writeheader()
            writer.writerows(adjudicated)

    if args.apply:
        if args.events is None:
            parser.error("--apply requires --events")
        apply_promotions(args.coverage, args.events, promotions)

    from collections import Counter
    verdicts = Counter(r["adjudication"] for r in adjudicated)
    print(json.dumps({
        "rows": len(adjudicated),
        "verdicts": dict(verdicts),
        "promotion_candidates": len(promotions),
        "applied": bool(args.apply),
        "report": str(args.report_out) if args.report_out else None,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

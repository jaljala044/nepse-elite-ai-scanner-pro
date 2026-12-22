#!/usr/bin/env python3
"""Adjudicate exchange-reported trading-start dates against Chukul first-bar evidence.

Joins three immutable evidence sets:

- NEPSE official security-classification capture (``listingDate`` /
  ``tradingStartDate`` per security),
- Chukul unadjusted daily-history capture (per-symbol raw JSON),
- the equity lifecycle coverage register.

For every coverage row it emits an adjudication class. Only rows where the
Chukul first positive-volume bar date exactly equals the official
``tradingStartDate`` (and the official listing/trading gap is a fresh-listing
pattern) are eligible to update the lifecycle reference date with ``--apply``.
The resulting event is an exchange-reported trading-start reference, never a
claim that the earliest contract-level execution has been independently proven. Everything else stays
``unverified``; conflicts are reported, never auto-resolved.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

NPT = timezone(timedelta(hours=5, minutes=45))
CHUKUL_COVERAGE_BOUNDARY = date(2012, 1, 1)

# Adjudicated Chukul phantom dates: bars published on non-session dates
# whose OHLC duplicates an adjacent real session (zero corroboration in
# zeuton/aabishkar2/HF-index/kaggle-floorsheet). See master-data
# docs/CHUKUL_PHANTOM_DATE_INGEST_FILTER_2026-11-29.md. Excluded so a
# phantom bar can never become a false first-trade date.
CHUKUL_PHANTOM_DATES = frozenset({
    "2015-02-19", "2015-12-04", "2015-12-25", "2019-03-09", "2021-03-08",
})
MAX_LISTING_GAP_DAYS = 45
MIGRATION_ARTIFACT_END = date(2008, 1, 1)
CLASSIFICATION_EVIDENCE_URI = "https://nepalstock.com.np/api/nots/security/classification"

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


def _chukul_bar_dates(payload: object) -> tuple[list[str], list[float], str | None]:
    """Return (NPT bar dates, volumes, error) from a Chukul historydata payload.

    The TradingView-style columns must be positionally aligned: ``vol`` must be
    a list of the same length as ``t`` when present, every timestamp must be a
    finite number, and every volume must be a finite non-negative number.
    Structural violations are reported via ``error`` rather than silently
    producing a partial series.
    """
    if not isinstance(payload, dict):
        return [], [], "payload_not_object"
    times = payload.get("t")
    vols = payload.get("vol")
    if not isinstance(times, list):
        return [], [], "missing_timestamps"
    if vols is None:
        vols = []
    if not isinstance(vols, list):
        return [], [], "volume_not_list"
    if vols and len(vols) != len(times):
        return [], [], "volume_length_mismatch"
    dates = []
    volumes = []
    for index, (ts, vol) in enumerate(zip(times, vols or [None] * len(times))):
        if not isinstance(ts, (int, float)) or isinstance(ts, bool) or not math.isfinite(ts):
            return [], [], f"invalid_timestamp_at_{index}"
        try:
            dates.append(datetime.fromtimestamp(ts, tz=NPT).date().isoformat())
        except (OverflowError, OSError, ValueError):
            return [], [], f"unrepresentable_timestamp_at_{index}"
        if vol is None:
            volumes.append(0.0)
            continue
        if not isinstance(vol, (int, float)) or isinstance(vol, bool) or not math.isfinite(vol) or vol < 0:
            return [], [], f"invalid_volume_at_{index}"
        volumes.append(float(vol))
    if vols and len(volumes) != len(times):
        return [], [], "volume_length_mismatch"
    return dates, volumes, None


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
        dates, vols, error = _chukul_bar_dates(payload)
        if error is not None:
            out[symbol] = {"error": error}
            continue
        kept = [(d, v) for d, v in zip(dates, vols)
                if d not in CHUKUL_PHANTOM_DATES]
        if kept:
            dates = [d for d, _ in kept]
            vols = [v for _, v in kept]
        valid = [d for d in dates if d]
        out[symbol] = {
            "first_bar_date": min(valid) if valid else None,
            "last_bar_date": max(valid) if valid else None,
            "first_positive_volume_date": _first_positive_volume_date(dates, vols),
            "bar_count": len([d for d in dates if d]),
            "response_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    return out


def _load_classification_by_id(classification_path: Path) -> dict[str, dict]:
    """Index official classification rows by security id, verifying symbol uniqueness."""
    rows = json.loads(classification_path.read_text(encoding="utf-8"))
    by_id: dict[str, dict] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        security_id = str(row.get("id") or "")
        symbol = row.get("symbol")
        if not security_id.isdigit() or not symbol:
            continue
        existing = by_id.get(security_id)
        if existing is not None and existing.get("symbol") != symbol:
            by_id[security_id] = {"_conflict": True}
            continue
        by_id.setdefault(security_id, row)
    return by_id


def adjudicate(coverage_path: Path, classification_path: Path,
               chukul_dir: Path) -> tuple[list[dict], list[dict]]:
    with coverage_path.open(encoding="utf-8-sig", newline="") as stream:
        coverage = [{k: (v or "").strip() for k, v in row.items()}
                    for row in csv.DictReader(stream)]
    classification = _load_classification_by_id(classification_path)
    chukul = _load_chukul_first_dates(chukul_dir)

    adjudicated: list[dict] = []
    promotions: list[dict] = []
    for row in coverage:
        symbol = row["symbol"]
        security_id = row["security_id"]
        # Lifecycle identity is the official security id; the symbol is only a
        # cross-check. Chukul payloads are symbol-keyed upstream, so the symbol
        # must still agree with the classification row for the same id.
        cls = classification.get(security_id, {})
        identity_conflict = bool(
            cls.get("_conflict") or (cls and cls.get("symbol") != symbol))
        if identity_conflict:
            cls = {}
        chu = chukul.get(symbol, {})
        chukul_error = chu.get("error", "")
        if chukul_error:
            chu = {}
        trading_start = _as_date(cls.get("tradingStartDate"))
        listing_date = _as_date(cls.get("listingDate"))
        chukul_first = _as_date(chu.get("first_positive_volume_date"))
        chukul_any = _as_date(chu.get("first_bar_date"))

        listing_gap = (trading_start - listing_date).days if trading_start and listing_date else None
        if identity_conflict:
            verdict = "security_id_symbol_conflict"
        elif not trading_start or not chukul_first:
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
            "chukul_error": chukul_error,
            "adjudication": verdict,
            "promotion_candidate": "yes" if promote else "no",
        }
        adjudicated.append(record)
        if promote:
            promotions.append(record)
    return adjudicated, promotions


def _display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def apply_promotions(coverage_path: Path, events_path: Path,
                     promotions: list[dict],
                     classification_path: Path, chukul_dir: Path) -> None:
    # Coverage CSV convention: unquoted header line, CRLF-free LF endings,
    # every data field double-quoted (QUOTE_ALL).
    classification_raw_path = _display_path(classification_path.parent)
    chukul_raw_path = _display_path(chukul_dir.parent)

    coverage_original = coverage_path.read_bytes()
    events_original = events_path.read_bytes()

    raw_lines = coverage_original.decode("utf-8-sig").splitlines()
    header_line = raw_lines[0]
    with coverage_path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames or COVERAGE_FIELDS
        rows = list(reader)
    promoted_ids = set()
    for row in rows:
        # Lifecycle identity is the security id; symbol is only a cross-check.
        match = next(
            (p for p in promotions
             if p["security_id"] == row["security_id"]
             and p["symbol"] == row["symbol"]),
            None,
        )
        if match is None:
            continue
        promoted_ids.add(row["security_id"])
        row["valid_from"] = match["official_trading_start_date"]
        row["valid_from_evidence_status"] = "verified_primary_notice"
        row["valid_from_evidence_uri"] = CLASSIFICATION_EVIDENCE_URI
        row["valid_from_evidence_note"] = (
            f"Official NEPSE security-classification API reports listingDate "
            f"{match['official_listing_date']} and tradingStartDate "
            f"{match['official_trading_start_date']} for security id "
            f"{match['security_id']} (raw capture {classification_raw_path}). "
            f"Independent Chukul unadjusted-history capture "
            f"({chukul_raw_path}/symbols/{match['symbol']}.json, sha256 "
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
    applied_promotions = [p for p in promotions if p["security_id"] in promoted_ids]
    for p in applied_promotions:
        event_date = p["official_trading_start_date"]
        compact = event_date.replace("-", "")
        key = (p["symbol"], "exchange_reported_trading_start_reference", event_date)
        if key in existing:
            continue
        writer.writerow({
            "event_id": f"EVT-{p['symbol']}-{compact}",
            "security_id": p["security_id"],
            "symbol": p["symbol"],
            "event_type": "exchange_reported_trading_start_reference",
            "event_date": event_date,
            "evidence_tier": "primary_nepse_notice",
            "source_url": CLASSIFICATION_EVIDENCE_URI,
            "source_label": "NEPSE official security-classification API",
            "review_status": "primary_exchange_reference_verified",
            "notes": (
                f"Official NEPSE classification API reports tradingStartDate "
                f"{event_date} (listingDate {p['official_listing_date']}, security id "
                f"{p['security_id']}); corroborated by Chukul unadjusted-history "
                f"first positive-volume bar on the same date "
                f"(raw {chukul_raw_path}/symbols/{p['symbol']}.json). This is an "
                f"exchange trading-start reference, not proof of first execution."
            ),
        })
        appended += 1

    # Coverage: preserve the original unquoted header line verbatim.
    cov_buf = io.StringIO()
    cov_buf.write(header_line + "\n")
    cov_writer = csv.DictWriter(cov_buf, fieldnames=fields,
                                quoting=csv.QUOTE_ALL, lineterminator="\n")
    cov_writer.writerows(rows)
    coverage_content = cov_buf.getvalue().encode("utf-8")
    events_append = buf.getvalue().encode("utf-8") if appended else b""
    if events_append and not events_original.endswith(b"\n"):
        events_append = b"\n" + events_append

    # Two-file update is not atomic; snapshot both originals and restore them
    # if either write fails so the registers never diverge.
    coverage_tmp = None
    try:
        fd, coverage_tmp = tempfile.mkstemp(
            dir=coverage_path.parent, prefix=coverage_path.name + ".", suffix=".tmp")
        with os.fdopen(fd, "wb") as stream:
            stream.write(coverage_content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(coverage_tmp, coverage_path)
        coverage_tmp = None
        if events_append:
            with events_path.open("ab") as stream:
                stream.write(events_append)
                stream.flush()
                os.fsync(stream.fileno())
    except BaseException:
        if coverage_tmp is not None:
            try:
                os.unlink(coverage_tmp)
            except OSError:
                pass
        coverage_path.write_bytes(coverage_original)
        events_path.write_bytes(events_original)
        raise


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
        apply_promotions(args.coverage, args.events, promotions,
                         args.classification, args.chukul_dir)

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

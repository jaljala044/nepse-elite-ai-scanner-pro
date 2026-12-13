#!/usr/bin/env python3
"""Intersect pinned Issue 5 gaps with reported suspension windows; review only."""
import argparse
import csv
import hashlib
import io
import json
from datetime import date
from pathlib import Path

PIN = "8b1191f0bf2096f2fea6f65426866614d7455fdf7279a9d3ea88fd7224935efd"
SYMBOLS = {"NLO", "AHPC", "BNL", "UNL", "SKBBL"}
WINDOWS = (
    ("NLO", "2018-12-03", "2018-12-04", "NLO_2018_REPORTED", "https://www.sharesansar.com/index.php/newsdetail/trading-of-nadep-laghubitta-and-nepal-lube-oil-has-been-suspended-by-nepse-due-to-delay-in-notification-of-dividend-decision"),
    ("BNL", "2024-12-17", "2024-12-17", "BNL_2024_REPORTED", "https://www.sharesansar.com/newsdetail/nepse-suspends-bottlers-nepal-limited-shares-calls-for-response-in-3-days-2024-12-17"),
    ("SKBBL", "2022-09-16", "2022-11-23", "SKBBL_2022_REPORTED", "https://www.sharesansar.com/index.php/newsdetail/share-trading-of-sana-kisan-skbbl-and-rmdc-laghubitta-resumed-from-today-2022-11-24"),
    ("SKBBL", "2023-07-09", "2023-07-23", "SKBBL_2023_PLANNED", "https://www.sharesansar.com/newsdetail/for-the-purpose-of-joint-integrated-transaction-share-trading-of-skbbl-and-rmdc-to-be-halted-from-ashad-24-2023-07-03"),
)
REPOS = {"jaljala044/nepse-smc-data", "jaljala044/nepse-history-starter"}


def intersect(raw: bytes, *, expected_sha256: str = PIN) -> dict:
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected_sha256:
        raise ValueError("gap inventory digest mismatch")
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    required = {"repository", "symbol", "trade_date", "gap_status",
                "canonical_promotion_allowed", "raw_source_modified"}
    headers = reader.fieldnames or []
    if len(headers) != len(set(headers)) or not required <= set(headers):
        raise ValueError("invalid gap headers")
    seen = set()
    keys = {}
    for row in reader:
        if None in row or any(v is None for v in row.values()):
            raise ValueError("malformed gap row")
        repo, symbol, day = (row[k] for k in ("repository", "symbol", "trade_date"))
        if (repo not in REPOS or not symbol or symbol != symbol.strip().upper()
                or date.fromisoformat(day).isoformat() != day
                or row["gap_status"] != "UNCLASSIFIED_NO_TRADE_OR_MISSING_OR_LIFECYCLE"
                or row["canonical_promotion_allowed"].lower() != "false"
                or row["raw_source_modified"].lower() != "false"):
            raise ValueError("invalid gap row")
        key = (repo, symbol, day)
        if key in seen:
            raise ValueError("duplicate gap row")
        seen.add(key)
        keys.setdefault((symbol, day), set()).add(repo)
    if not seen:
        raise ValueError("empty gap inventory")
    rows = []
    for (symbol, day), repos in sorted(keys.items()):
        if symbol not in SYMBOLS:
            continue
        matches = [{"event_id": eid, "source_url": url} for s, start, end, eid, url in WINDOWS
                   if s == symbol and start <= day <= end]
        rows.append({"symbol": symbol, "trade_date": day, "gap_sources": sorted(repos),
                     "reported_window_matches": matches,
                     "disposition": "UNRESOLVED_REVIEW_ONLY",
                     "canonical_promotion_allowed": False, "training_promotion_allowed": False})
    return {"input_sha256": digest, "source_rows": len(seen), "unique_keys": len(keys),
            "priority_keys": len(rows), "matched_keys": sum(bool(r["reported_window_matches"]) for r in rows),
            "matched_source_rows": sum(len(r["gap_sources"]) for r in rows if r["reported_window_matches"]),
            "canonical_or_training_promotion": False, "raw_source_modified": False, "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gaps", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = intersect(args.gaps.read_bytes())
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, sort_keys=True)
        stream.write("\n")


if __name__ == "__main__":
    main()

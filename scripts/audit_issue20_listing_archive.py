"""Review-only listing comparison using existing pinned archive audit."""
import argparse
import csv
import hashlib
import json
from bisect import bisect_left
from collections import Counter
from datetime import date
from pathlib import Path

PINS = {
    "jaljala044/nepse-smc-data": "937cfcf93d78dfcf28a9f09bb13291447988157b",
    "jaljala044/nepse-history-starter": "b60728d39f34e0f9e428675d817fd52ed2784da6",
}
OPEN = {"project_accepted_open", "verified_open", "verified_exceptional_open"}

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def canonical(value):
    d = date.fromisoformat(value)
    if d.isoformat() != value:
        raise ValueError("noncanonical date")
    return d

def derive(day, sessions):
    if not sessions or day < sessions[0] or day > sessions[-1]:
        return ""
    return sessions[bisect_left(sessions, day)].isoformat()

def classify(listing, first, delay_limit):
    if not first:
        return "no_archive_coverage", "", "no_valid_observation"
    gap = (canonical(first) - listing).days
    if gap < 0:
        return "date_suspect", gap, "observation_before_listing"
    if gap > delay_limit:
        return "archive_boundary_unresolved", gap, "late_archive_or_lifecycle_boundary"
    return "date_consistent_with_archive", gap, "within_review_threshold_not_proof"

def build(candidates, calendar, universe, audit, delay_limit=30):
    if type(delay_limit) is not int or delay_limit < 0:
        raise ValueError("invalid delay limit")
    if len(candidates) != 77 or len({r["symbol"] for r in candidates}) != 77 or len({r["security_id"] for r in candidates}) != 77:
        raise ValueError("expected 77 unique candidates")
    identities = {r["symbol"]: r for r in universe}
    if len(identities) != len(universe):
        raise ValueError("duplicate universe symbols")
    statuses = {}
    for r in calendar:
        d = canonical(r["date"])
        if d in statuses or r["status"] not in OPEN | {"verified_closed", "verified_exceptional_closed"}:
            raise ValueError("invalid or duplicate calendar entry")
        statuses[d] = r["status"]
    sessions = sorted(d for d,s in statuses.items() if s in OPEN)
    result = []
    for repo, pin in PINS.items():
        source = audit["repositories"][repo]
        files = source["files"]
        if source["commit_sha"] != pin or source["download_errors"] or source["file_count"] != len(files) or source["files_audited"] != len(files):
            raise ValueError("incomplete or unpinned archive")
        index = {f["symbol"]: f for f in files}
        if len(index) != len(files):
            raise ValueError("duplicate source symbols")
        for r in sorted(candidates, key=lambda r: r["symbol"]):
            symbol = r["symbol"]
            identity = identities[symbol]
            if identity["security_id"] != r["security_id"] or identity["instrument_type"].lower() != "equity" or r["instrument_type"] != "equity":
                raise ValueError("identity mismatch: " + symbol)
            listing = canonical(r["original_listing_date"])
            f = index.get(symbol, {})
            first = f.get("first_date") or ""
            status, gap, reason = classify(listing, first, delay_limit)
            derived = derive(listing, sessions)
            result.append({**r, "source_repository": repo, "source_commit": pin,
                "source_file_sha256": f.get("sha256", ""),
                "first_raw_ohlcv_date": f.get("first_raw_date") or "",
                "first_positive_volume_date": f.get("first_positive_volume_date") or "", "first_valid_ohlcv_date": first,
                "last_valid_ohlcv_date": f.get("last_date") or "", "listing_gap_days": gap,
                "comparison_status": status, "review_reason": reason,
                "derived_trading_start_candidate": derived,
                "calendar_status": statuses.get(canonical(derived), "") if derived else "outside_open_calendar_range",
                "invalid_row_count": len(f["invalid_rows"]) if f else "",
                "duplicate_date_count": len(f["duplicate_dates"]) if f else "",
                "eligibility_allowed": False})
    return result

def archive_lineage(result):
    """Matching bytes prove duplication, differing bytes do not prove independence."""
    by_symbol = {}
    for row in result:
        by_symbol.setdefault(row["symbol"], []).append(row)
    counts = Counter()
    for group in by_symbol.values():
        hashes = [row["source_file_sha256"] for row in group]
        if len(group) != len(PINS) or not all(hashes):
            status = "incomplete_source_evidence"
        elif len(set(hashes)) == 1:
            status = "identical_archive_bytes"
        else:
            status = "different_bytes_independence_unverified"
        counts[status] += 1
        for row in group:
            row["archive_lineage_status"] = status
            row["source_independence_verified"] = False
    return dict(counts)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("candidates", "calendar", "universe", "audit", "output"):
        p.add_argument("--" + arg, type=Path, required=True)
    p.add_argument("--delay-limit", type=int, default=30)
    a = p.parse_args()
    result = build(rows(a.candidates), rows(a.calendar), rows(a.universe), json.loads(a.audit.read_text()), a.delay_limit)
    lineage_counts = archive_lineage(result)
    a.output.mkdir(parents=True, exist_ok=True)
    target = a.output / "listing_archive_comparison.csv"
    with target.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(result[0]))
        w.writeheader()
        w.writerows(result)
    summary = {"rows": len(result), "counts": dict(Counter(r["comparison_status"] for r in result)),
               "delay_limit_calendar_days": a.delay_limit, "eligibility_allowed": False,
               "inputs_sha256": {k: digest(getattr(a,k)) for k in ("candidates","calendar","universe","audit")},
               "comparison_sha256": digest(target),
               "archive_lineage_counts_by_symbol": lineage_counts,
               "evidence_tier_counts": dict(Counter(r["evidence_tier"] for r in result)),
               "calendar_status_counts": dict(Counter(r["calendar_status"] for r in result)),
               "limitations": ["Archive first valid observation is not first executed trade.", "Symbol join is not historical identity proof.", "Raw and positive-volume boundaries describe archived observations only; missing values remain unknown.", "Calendar next observed open is a research candidate, not certified first trade.", "Delay threshold is triage only."]}
    (a.output / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps(summary))

if __name__ == "__main__":
    main()

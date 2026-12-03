#!/usr/bin/env python3
"""Merge prior-period fundamental sources with conflict quarantine
(V77).

Inputs are ``prior_fundamentals`` JSONL files from different sources
(ShareSansar announcement titles, P158 text-PDF extractions, P158 OCR
extractions). Records are keyed by (symbol, quarter, fiscal-year
span). When two sources report materially different ``net_profit``
for the SAME period (>2% relative difference, or sign disagreement),
the key is quarantined: it is written to the conflicts output and
EXCLUDED from the merged priors — a silent preference would let an
unverified source overwrite authenticated evidence.

When values agree within tolerance, the preferred source wins
(ShareSansar announcement titles first for series consistency, then
P158 text extraction, then P158 OCR) and ALL candidate values are
recorded under ``prior_candidates`` for audit.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

PERIOD_RE = re.compile(
    r"(\d+)(?:st|nd|rd|th)\s+Quarter\s+(\d+)/(\d+)", re.I)
TOLERANCE = 0.02
SOURCE_RANK = {
    "sharesansar-announcement-title": 0,
    "nepse-p158-filing-pdf": 1,
    "p158-ocr": 2,
}


def period_key(p: dict) -> tuple | None:
    per = p.get("reporting_period") or p.get("reporting_period_label")
    m = PERIOD_RE.search(str(per or ""))
    if not m:
        return None
    return (p.get("symbol"), int(m.group(1)),
            int(m.group(2)), int(m.group(3)))


def np_value(p: dict):
    cm = p.get("canonical_metrics") or {}
    v = cm.get("net_profit")
    return float(v) if isinstance(v, (int, float)) else None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--inputs", nargs="+", required=True,
                    help="prior JSONL files in precedence order")
    ap.add_argument("--out", required=True)
    ap.add_argument("--conflicts", required=True)
    ap.add_argument("--summary", required=True)
    args = ap.parse_args()

    groups: dict[tuple, list[dict]] = {}
    for f in args.inputs:
        for line in Path(f).read_text().splitlines():
            if not line.strip():
                continue
            p = json.loads(line)
            k = period_key(p)
            if k:
                groups.setdefault(k, []).append(p)

    merged, conflicts = [], []
    for k, cands in groups.items():
        vals = [(np_value(c), c) for c in cands]
        vals = [(v, c) for v, c in vals if v is not None]
        distinct = {round(v, 2) for v, _ in vals}
        if len(distinct) > 1:
            base = min(vals, key=lambda vc: abs(vc[0]))[0] \
                if vals else 0.0
            divergent = any(
                base != 0 and abs(v - base) / abs(base) > TOLERANCE
                for v, _ in vals) or \
                (base == 0 and any(v != 0 for v, _ in vals))
            if divergent:
                conflicts.append({
                    "symbol": k[0], "reporting_period":
                        cands[0].get("reporting_period"),
                    "reason": "conflicting_same_period_values",
                    "tolerance": TOLERANCE,
                    "candidates": [{
                        "source": c.get("source"),
                        "net_profit": np_value(c),
                        "unit": c.get("unit"),
                        "statement_basis": c.get("statement_basis"),
                        "figures_basis": c.get("figures_basis"),
                        "publication_dates":
                            c.get("publication_dates"),
                        "capture_id": c.get("capture_id"),
                    } for c in cands]})
                continue
        # agree within tolerance -> preferred source wins
        best = min(cands, key=lambda c: SOURCE_RANK.get(
            c.get("source", ""), 9))
        best = dict(best)
        best["prior_candidates"] = [{
            "source": c.get("source"),
            "net_profit": np_value(c),
            "publication_dates": c.get("publication_dates"),
            "capture_id": c.get("capture_id"),
        } for c in cands]
        merged.append(best)

    for path, rows in ((args.out, merged), (args.conflicts, conflicts)):
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w") as fh:
            for r in rows:
                fh.write(json.dumps(r) + "\n")
    summary = {"merged_priors": len(merged),
               "quarantined_conflicts": len(conflicts),
               "symbols": len({p["symbol"] for p in merged}),
               "output": args.out, "conflicts_output": args.conflicts}
    Path(args.summary).write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Two-source gate: every resolved exception disposition must cite at least
two independent sources.

A disposition is "resolved" when it starts with ``resolved_``. Independence
is counted across distinct authorities: the pipe-separated archive
repositories in ``source_repository`` plus the resolution ``authority``
recorded in ``resolution_evidence`` (e.g. explicit user designation or a
captured NEPSE field scope). One archive alone never resolves a conflict;
quarantined dispositions are exempt by definition.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path


def _authority(record: dict) -> str:
    try:
        return str(json.loads(record.get("resolution_evidence") or "{}").get("authority") or "")
    except (ValueError, TypeError):
        return ""


def source_authorities(record: dict) -> set[str]:
    repos = {r.strip() for r in (record.get("source_repository") or "").split("|") if r.strip()}
    authority = _authority(record)
    if authority:
        repos.add(f"authority:{authority}")
    return repos


def violations(rows) -> list[str]:
    out = []
    for i, r in enumerate(rows, 1):
        disposition = (r.get("disposition") or "").strip()
        if not disposition.startswith("resolved"):
            continue
        authorities = source_authorities(r)
        if len(authorities) < 2:
            out.append(f"record {i} ({r.get('symbol')}/{r.get('trade_date')}): "
                       f"resolved disposition cites {len(authorities)} source(s) < 2")
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ledger_csv", type=Path)
    a = p.parse_args()
    with a.ledger_csv.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    errors = violations(rows)
    resolved = sum(1 for r in rows if (r.get("disposition") or "").startswith("resolved"))
    print(json.dumps({"rows": len(rows), "resolved": resolved,
                      "violations": errors}, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

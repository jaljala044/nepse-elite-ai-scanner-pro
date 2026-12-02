#!/usr/bin/env python3
"""Run actual investment-horizon reviews against store-authenticated
fundamental and valuation records (T09).

Loads ``fundamental_observation`` and ``valuation`` records from the
evidence store populated by ``populate_fundamental_evidence_store.py``,
resolves them through ``research_trust.resolve_record_ids`` (the only
path that can produce ``authenticated_store`` trust), and calls
``investment_horizon.generate_investment_review`` per symbol that has
both record types.

Output is research-only: ``production_eligible`` is always false and no
BUY rating is produced. Symbols missing either record type are reported
as ``missing_evidence`` — never imputed.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from app import evidence_store
from app.investment_horizon import generate_investment_review
from app.research_trust import resolve_record_ids


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--database", required=True)
    ap.add_argument("--as-of-date", required=True)
    ap.add_argument("--as-of-timestamp", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    by_type = {}
    for rtype in ("fundamental_observation", "valuation"):
        recs = evidence_store.load_evidence_records(
            database_path=args.database, record_type=rtype)
        by_type[rtype] = {r.get("symbol"): r.get("record_id")
                          for r in recs if r.get("symbol")}
        print(f"{rtype}: {len(by_type[rtype])} records", flush=True)

    common = sorted(set(by_type["fundamental_observation"])
                    & set(by_type["valuation"]))
    only_f = sorted(set(by_type["fundamental_observation"])
                    - set(by_type["valuation"]))
    results = []
    for sym in common:
        ids = [by_type["fundamental_observation"][sym],
               by_type["valuation"][sym]]
        items, errors = resolve_record_ids(ids, database_path=args.database)
        if errors:
            results.append({"symbol": sym, "status": "resolution_failed",
                            "errors": errors})
            continue
        payloads = {rid: it for rid, it in items.items()}
        fund = next((p for rid, p in payloads.items()
                     if rid == ids[0]), None)
        val = next((p for rid, p in payloads.items()
                    if rid == ids[1]), None)
        review = generate_investment_review(
            {"symbol": sym, "fundamentals": fund, "valuation": val,
             "as_of_date": args.as_of_date},
            as_of_date=args.as_of_date,
            as_of_timestamp=args.as_of_timestamp)
        review["evidence_record_ids"] = ids
        review["fundamentals_trust_tier"] = (fund or {}).get("trust_tier")
        review["valuation_trust_tier"] = (val or {}).get("trust_tier")
        results.append(review)

    for sym in only_f:
        results.append({"symbol": sym, "status": "missing_valuation",
                        "note": "fundamental record exists; valuation "
                                "record absent — not imputed"})

    summary = {
        "generated_at": args.as_of_timestamp,
        "as_of_date": args.as_of_date,
        "symbols_with_both_records": len(common),
        "symbols_fundamentals_only": len(only_f),
        "review_candidates":
            sum(1 for r in results
                if r.get("status") == "review_candidate"),
        "withheld":
            sum(1 for r in results
                if r.get("status") not in ("review_candidate",)),
        "production_eligible": False,
        "results": results,
    }
    Path(args.out).write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: v for k, v in summary.items()
                      if k != "results"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

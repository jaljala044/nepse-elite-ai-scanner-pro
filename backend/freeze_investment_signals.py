#!/usr/bin/env python3
"""Freeze investment-horizon review outcomes as immutable research
signals (T11).

Only ``NO_TRADE`` decisions are freezable under the signal-tracking
contract — ``RESEARCH_REVIEW_ONLY`` candidates are recorded in
``investment_reviews.json`` but cannot be frozen as signals (the store
rejects non-NO-TRADE actions by design). Withheld reviews are frozen
with their record IDs, trust tiers and reasons so outcomes can be
tracked later without rewriting the original decision.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.signal_store import store_signal
from app.signal_tracking import freeze_signal

METHODOLOGY = "v31_investment_review_v1"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reviews", required=True,
                    help="investment_reviews.json from "
                         "run_investment_reviews.py")
    ap.add_argument("--decision-time", required=True,
                    help="timezone-aware evaluation timestamp")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    data = json.loads(Path(args.reviews).read_text())
    frozen, skipped, errors = [], [], []
    for r in data.get("results", []):
        # Review actions use "NO_TRADE"; the signal contract uses "NO TRADE".
        if r.get("action") not in ("NO TRADE", "NO_TRADE"):
            skipped.append({"symbol": r.get("symbol"),
                            "action": r.get("action"),
                            "reason": "non_NO_TRADE_actions_are_not_"
                                      "freezable_by_contract"})
            continue
        ids = r.get("evidence_record_ids") or []
        evidence = [{"evidence_id": rid,
                     "available_at": args.decision_time}
                    for rid in ids]
        try:
            envelope = freeze_signal(
                symbol=r["symbol"], decision_time=args.decision_time,
                horizon="investment", action="NO TRADE",
                methodology=METHODOLOGY, evidence=evidence,
                details={
                    "status": r.get("status"),
                    "reasons": r.get("reasons"),
                    "fundamentals_trust_tier":
                        r.get("fundamentals_trust_tier"),
                    "valuation_trust_tier": r.get("valuation_trust_tier"),
                    "production_eligible": False,
                })
            result = store_signal(envelope)
            frozen.append({"symbol": r["symbol"],
                           "signal_id": envelope["signal_id"],
                           "store_status": result["status"]})
        except Exception as exc:  # noqa: BLE001
            errors.append({"symbol": r.get("symbol"),
                           "error": f"{type(exc).__name__}: {exc}"})

    summary = {
        "decision_time": args.decision_time,
        "methodology": METHODOLOGY,
        "frozen": len(frozen),
        "skipped_non_no_trade": len(skipped),
        "errors": errors,
        "signals": frozen,
        "skipped": skipped[:50],
        "note": "NO_TRADE signals only; RESEARCH_REVIEW_ONLY candidates "
                "remain in investment_reviews.json. No outcomes recorded "
                "— forward returns require future sessions.",
        "production_eligible": False,
    }
    Path(args.out).write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: v for k, v in summary.items()
                      if k not in ("signals", "skipped")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

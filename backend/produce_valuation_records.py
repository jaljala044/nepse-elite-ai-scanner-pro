#!/usr/bin/env python3
"""Produce actual valuation records from extracted fundamentals and
point-in-time OHLCV closes.

Inputs:
  --observations  fundamental_observations.jsonl (extractor output)
  --ohlcv-dir     directory of <SYM>_OHLCV.csv files (Date,Open,High,
                  Low,Close,Volume)
  --as-of         timezone-aware evaluation timestamp
  --out           output directory for valuation_observations.jsonl

Only the latest reported period per symbol is valued (the extractor
currently yields one period per symbol); growth metrics are reported
unavailable until multi-period fundamentals exist. No price is
fabricated: symbols without eligible OHLCV simply get
``pit_price_unavailable``.
"""
from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime
from pathlib import Path

from app.valuation_producer import compute_valuation_metrics, pit_price


def load_prices(ohlcv_dir: Path, symbol: str) -> list[dict]:
    path = ohlcv_dir / f"{symbol}_OHLCV.csv"
    if not path.exists():
        return []
    rows = []
    with path.open(newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            rows.append({"date": row.get("Date"), "close": row.get("Close")})
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--observations", required=True)
    ap.add_argument("--ohlcv-dir", required=True)
    ap.add_argument("--as-of", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    cutoff = datetime.fromisoformat(args.as_of.replace("Z", "+00:00"))
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    records = []
    priced = 0
    for line in Path(args.observations).read_text().splitlines():
        if not line.strip():
            continue
        obs = json.loads(line)
        symbol = obs.get("symbol")
        rows = load_prices(Path(args.ohlcv_dir), symbol) if symbol else []
        price, price_date = pit_price(rows, as_of=cutoff)
        if price is not None:
            priced += 1
        result = compute_valuation_metrics(
            obs, price=price, price_date=price_date, as_of=args.as_of)
        result["symbol"] = symbol
        result["sector"] = obs.get("sector")
        result["reporting_period"] = obs.get("reporting_period")
        result["source_sha256"] = obs.get("source_sha256")
        records.append(result)

    with (out_dir / "valuation_observations.jsonl").open("w") as fh:
        for rec in records:
            fh.write(json.dumps(rec) + "\n")

    computed = sum(1 for r in records if r["status"] == "computed")
    summary = {
        "generated_at": datetime.now().astimezone().isoformat(),
        "as_of": args.as_of,
        "valuation_records": len(records),
        "computed": computed,
        "priced_symbols": priced,
        "unpriced_symbols": len(records) - priced,
        "growth_metrics": "unavailable_until_multi_period_fundamentals",
        "note": "Actual computed records only; unsupported inputs are "
                "reported under 'unavailable', never fabricated.",
    }
    (out_dir / "valuation_summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

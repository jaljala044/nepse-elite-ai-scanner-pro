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

from app.valuation_producer import (
    _period_key, compute_valuation_metrics, pit_price)


def load_prices(ohlcv_dir: Path, symbol: str
                ) -> tuple[list[dict], str | None]:
    """Return (rows, sha256-of-file-bytes) for PIT price evidence."""
    import hashlib
    path = ohlcv_dir / f"{symbol}_OHLCV.csv"
    if not path.exists():
        return [], None
    raw = path.read_bytes()
    rows = []
    import io
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        rows.append({"date": row.get("Date"), "close": row.get("Close")})
    return rows, hashlib.sha256(raw).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--observations", required=True)
    ap.add_argument("--ohlcv-dir", required=True)
    ap.add_argument("--as-of", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--identity-refs", default=None,
                    help="P167 security-reference handoffs JSON; symbols "
                         "absent or lacking listing eligibility are "
                         "marked and cannot authorize signals")
    ap.add_argument("--priors", default=None,
                    help="JSONL of prior-period fundamentals "
                         "(build_p158_prior_fundamentals output); "
                         "matched by symbol + same quarter, prior FY")
    args = ap.parse_args()

    cutoff = datetime.fromisoformat(args.as_of.replace("Z", "+00:00"))
    from app.valuation_producer import _exchange_date
    decision_exchange_date = _exchange_date(cutoff)

    identity_refs = {}
    if args.identity_refs:
        hrefs = json.loads(Path(args.identity_refs).read_text())
        for rec in (hrefs.get("agent1_ohlcv_identity_refs", {})
                    .get("records") or []):
            identity_refs[rec.get("symbol")] = rec

    # Prior-period fundamentals keyed (symbol, fy_start, quarter) for
    # YoY growth — same quarter index, strictly earlier fiscal year.
    priors = {}
    if args.priors:
        for line in Path(args.priors).read_text().splitlines():
            if not line.strip():
                continue
            p = json.loads(line)
            key = _period_key(p.get("reporting_period")
                              or p.get("reporting_period_label"))
            if key and p.get("symbol"):
                priors[(p["symbol"], key[0], key[1])] = p

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    records = []
    priced = 0
    for line in Path(args.observations).read_text().splitlines():
        if not line.strip():
            continue
        obs = json.loads(line)
        symbol = obs.get("symbol")

        # Historical lifecycle eligibility (CASE I): the identity must
        # be a certified ordinary equity whose listing/trading start
        # precedes the exchange-local decision date.
        ref = identity_refs.get(symbol)
        eligible = False
        if isinstance(ref, dict):
            start = ref.get("trading_start_date") \
                or ref.get("listing_date")
            try:
                from datetime import date as _d
                # Lifecycle boundaries (CASE I/J): ordinary equity,
                # active at decision, listing/trading commenced on or
                # before the exchange-local decision date, and no
                # verified delisting/suspension boundary crossed.
                boundaries = []
                for key in ("delisting_date", "suspension_date",
                            "suspension_start_date"):
                    v = ref.get(key)
                    if v:
                        boundaries.append(_d.fromisoformat(str(v)[:10]))
                terminated = any(
                    b <= decision_exchange_date for b in boundaries)
                # V86: effective-dated identity — when the reference
                # carries explicit validity bounds, the decision date
                # must fall inside them.
                in_window = True
                vf = ref.get("valid_from") or ref.get("identity_valid_from")
                vt = ref.get("valid_to") or ref.get("identity_valid_to")
                try:
                    if vf and _d.fromisoformat(str(vf)[:10]) \
                            > decision_exchange_date:
                        in_window = False
                    if vt and _d.fromisoformat(str(vt)[:10]) \
                            < decision_exchange_date:
                        in_window = False
                except (TypeError, ValueError):
                    in_window = False
                eligible = bool(
                    in_window
                    and ref.get("in_canonical_master") is not False
                    and ref.get("instrument_type") == "EQ"
                    and ref.get("eligibility")
                    == "active_equity_with_isin"
                    and ref.get("active_status") in (None, "A", "active")
                    and start
                    and _d.fromisoformat(str(start)[:10])
                    <= decision_exchange_date
                    and not terminated)
            except (TypeError, ValueError):
                eligible = False
        obs["security_identity_status"] = (
            "ordinary_equity_listed" if eligible else
            "identity_not_listing_eligible")
        obs["identity"] = {
            "isin": (ref or {}).get("isin"),
            "instrument_type": (ref or {}).get("instrument_type"),
            "in_p167_handoff": ref is not None,
        }
        # Price evidence is research-lineage OHLCV, not release-gate
        # admitted — recorded honestly, never promoted.
        obs["price_evidence_tier"] = "research_lineage_unadmitted"
        obs["price_release_gate"] = "not_admitted"
        rows, price_sha = load_prices(Path(args.ohlcv_dir), symbol) \
            if symbol else ([], None)
        price, price_date, _ = pit_price(rows, as_of=cutoff,
                                       price_source_sha256=price_sha)
        if price is not None:
            priced += 1
        obs_with_price = dict(obs)
        obs_with_price["price_source_sha256"] = price_sha
        cur_key = _period_key(obs.get("reporting_period"))
        prior = priors.get((symbol, cur_key[0] - 1, cur_key[1])) \
            if cur_key else None
        result = compute_valuation_metrics(
            obs_with_price, price=price, price_date=price_date,
            prior_fundamentals=prior, as_of=args.as_of)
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

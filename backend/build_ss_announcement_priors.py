#!/usr/bin/env python3
"""Build ``prior_fundamentals`` records from ShareSansar financial
announcement titles (T03 gap closure).

ShareSansar publishes one announcement per reported quarter whose
title already contains the parsed headline figure, e.g.::

    "Everest Bank Limited has posted a net profit of Rs 1.25 billion
     and published its 1st quarter company analysis of the fiscal
     year 2083/84."

These titles are acquisition-time third-party summaries (rounded to
2 decimals) — they are NOT a substitute for the underlying audited
statement, so every record is emitted with
``trust_tier=research_lineage_unadmitted`` and full title provenance.
They exist to give the valuation producer real point-in-time
same-quarter history for YoY growth; nothing is admitted.

Only ``net_profit``/``net_loss`` figures are extracted — titles do
not carry revenue, equity, or debt, so those metrics remain
honestly unavailable rather than imputed.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

QWORDS = {"1st": "1st", "2nd": "2nd", "3rd": "3rd", "4th": "4th"}
PERIOD_RE = re.compile(
    r"its\s+(1st|2nd|3rd|4th)\s+quarter\s+company\s+analysis\s+of\s+"
    r"the\s+fiscal\s+year\s+(\d{4})/(\d{2,4})", re.I)
PROFIT_RE = re.compile(
    r"net\s+(profit|loss)\s+of\s+(?:Rs\.?\s*)?([\d,]+(?:\.\d+)?)\s*"
    r"(billion|million|thousands?|crore|lakhs?)\b", re.I)
# -> multiplier converting the stated unit into Rs. '000
UNIT_TO_000 = {"billion": 1e6, "millions": 1e3, "million": 1e3,
               "thousands": 1.0, "thousand": 1.0, "crore": 1e4,
               "crores": 1e4, "lakh": 1e2, "lakhs": 1e2}


def parse_announcements(raw_dir: Path) -> list[dict]:
    path = raw_dir / "financial_announcements.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text()).get("data", [])
    except Exception:  # noqa: BLE001
        return []
    out = []
    for row in data:
        title = re.sub(r"<[^>]+>", "", row.get("title", ""))
        pm = PERIOD_RE.search(title)
        vm = PROFIT_RE.search(title)
        if not pm or not vm:
            continue
        q, fy_a, fy_b = pm.group(1), int(pm.group(2)), int(pm.group(3))
        kind = vm.group(1).lower()
        amount_str = vm.group(2)
        try:
            amount = float(amount_str.replace(",", ""))
        except ValueError:
            continue
        unit = vm.group(3).lower()
        mult = UNIT_TO_000.get(unit)
        if mult is None:
            continue
        decimals = (len(amount_str.split(".")[1])
                    if "." in amount_str else 0)
        value_000 = amount * mult
        if kind == "loss":
            value_000 = -value_000
        fy = f"{fy_a}/{fy_b if fy_b > 99 else fy_b + 2000}"
        out.append({
            "reporting_period": f"{q} Quarter {fy}",
            "reporting_quarter": int(q[0]),
            "bs_fiscal_year": fy,
            "net_profit_000": round(value_000, 4),
            # V85: stated precision — half of the last stated digit,
            # converted into Rs. '000, is the maximum rounding error
            # of the title figure.
            "stated_unit": unit,
            "stated_decimals": decimals,
            "precision_bound_000": round(
                0.5 * (10 ** -decimals) * mult, 6),
            "publication_date": row.get("published_date"),
            "announcement_slug": row.get("slug"),
            "announcement_url": (
                "https://www.sharesansar.com/announcementdetail/"
                + row["slug"] if row.get("slug") else None),
            "title": title.strip(),
        })
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--evidence-dir", required=True,
                    help="shareSansar fundamentals evidence dir")
    ap.add_argument("--out", required=True)
    ap.add_argument("--summary", required=True)
    args = ap.parse_args()

    ev = Path(args.evidence_dir)
    manifest = json.loads((ev / "manifest.json").read_text())
    fetched = {a["symbol"]: a.get("fetched_at")
               for a in manifest.get("artifacts", [])}
    priors = []
    per_symbol = {}
    for sym_dir in sorted((ev / "raw").iterdir()):
        if not sym_dir.is_dir():
            continue
        sym = sym_dir.name
        rows = parse_announcements(sym_dir)
        if not rows:
            continue
        # dedupe identical period rows (keep first = latest fetch order)
        seen = set()
        for r in rows:
            key = (r["reporting_period"], r["net_profit_000"])
            if key in seen:
                continue
            seen.add(key)
            priors.append({
                "symbol": sym,
                "reporting_period": r["reporting_period"],
                "reporting_period_label": r["reporting_period"],
                "unit": "Rs. '000",
                "unit_normalization_factor": 1.0,
                "unit_hint": "announcement_title_unit_converted",
                "statement_basis": "unspecified",
                "figures_basis": "quarterly_cumulative_as_reported",
                "canonical_metrics": {
                    "net_profit": r["net_profit_000"],
                },
                "metric_provenance": {
                    "net_profit": {
                        "status": "announcement_title_rounded",
                        "basis_note": "ytd_cumulative_as_reported",
                        "precision": "2dp_in_stated_unit",
                        "stated_unit": r.get("stated_unit"),
                        "stated_decimals": r.get("stated_decimals"),
                        "precision_bound_000":
                            r.get("precision_bound_000"),
                        "title": r["title"],
                        "announcement_slug": r.get("announcement_slug"),
                        "announcement_url": r.get("announcement_url"),
                    },
                },
                "publication_dates": [r["publication_date"]]
                if r["publication_date"] else [],
                "fetched_at": fetched.get(sym),
                "source": "sharesansar-announcement-title",
                "source_class": "third_party_republisher",
                "trust_tier": "research_lineage_unadmitted",
                "admitted": False,
            })
            per_symbol.setdefault(sym, set()).add(
                r["reporting_period"])

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as fh:
        for p in priors:
            fh.write(json.dumps(p) + "\n")
    summary = {
        "prior_records": len(priors),
        "symbols": len(per_symbol),
        "periods": sorted({p["reporting_period"] for p in priors}),
        "output": str(out),
    }
    Path(args.summary).write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: v for k, v in summary.items()
                      if k != "periods"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

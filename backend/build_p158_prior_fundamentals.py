#!/usr/bin/env python3
"""Adapt extracted P158 observations into producer-compatible
``prior_fundamentals`` records and regenerate valuation observations
with real multi-period growth (T03).

Only observations with a content-confirmed reporting quarter, a
BS fiscal year, a detected unit convertible to the observation
universe's ``Rs. '000`` convention, and at least one growth input
(net profit or operating income) are emitted. Everything else is
reported as ineligible — never imputed.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

QWORDS = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}
# These values are already expressed per share and must never inherit the
# statement-wide Rs/thousand/million multiplier.
PER_SHARE_METRICS = {"eps", "book_value_per_share"}


def to_prior(rec: dict, target_unit: str = "Rs. '000") -> dict | None:
    """Return a fundamentals-shaped dict usable as prior_fundamentals,
    or None when the period/unit evidence is insufficient."""
    if rec.get("status") != "extracted":
        return None
    fy = rec.get("bs_fiscal_year")
    q = rec.get("reporting_quarter")
    cm = rec.get("canonical_metrics") or {}
    if not fy or not q or q not in QWORDS:
        return None
    if rec.get("period_conflict") or rec.get("period_boundary_ambiguous"):
        return None
    if rec.get("unit_conflict"):
        return None
    # V71: growth inputs must not come from ambiguous OCR extractions.
    prov = rec.get("metric_provenance") or {}
    growth_inputs = [k for k in ("net_profit",
                                 "total_operating_income")
                     if cm.get(k) is not None]
    if growth_inputs and all(
            (prov.get(k) or {}).get("ambiguous")
            for k in growth_inputs):
        return None
    if not (cm.get("net_profit") is not None
            or cm.get("total_operating_income") is not None):
        return None
    # Unit normalization: reported value x multiplier = rupees.
    # Target unit '000 -> divide rupees by 1000.
    mult = rec.get("unit_multiplier")
    unit_hint = rec.get("unit_hint") or ""
    normalized = {}
    factor = None
    if mult:
        # multiplier already expresses value->rupees; to '000 divide 1e3
        factor = mult / 1000.0
    elif "thousand" in unit_hint or "'000" in unit_hint:
        factor = 1.0
    for k, v in cm.items():
        if (prov.get(k) or {}).get("ambiguous"):
            continue  # V71: ambiguous values never enter priors
        if k in PER_SHARE_METRICS:
            normalized[k] = v
        elif isinstance(v, (int, float)) and factor is not None:
            normalized[k] = round(v * factor, 4)
        else:
            normalized[k] = v
    period_label = f"{QWORDS[q]} Quarter {fy}"
    eff = rec.get("effective_date")
    pub = None
    if eff:
        try:
            pub = datetime.fromisoformat(eff).date().isoformat()
        except ValueError:
            pub = str(eff)[:10]
    return {
        "symbol": rec.get("symbol"),
        "reporting_period": period_label,
        "reporting_period_label": period_label,
        "unit": target_unit if factor is not None else rec.get("unit_hint"),
        "unit_normalization_factor": factor,
        "unit_hint": rec.get("unit_hint"),
        "statement_basis": rec.get("statement_basis_hint")
                            or "unspecified",
        "figures_basis": "quarterly_cumulative_as_reported",
        "canonical_metrics": normalized,
        "publication_dates": [pub] if pub else [],
        "fetched_at": rec.get("retrieved_at"),
        "source_sha256": {"p158_pdf_sha256": rec.get("sha256")},
        "payload_path": rec.get("payload_path"),
        "capture_id": rec.get("capture_id"),
        "isin": rec.get("isin"),
        "classification": rec.get("classification"),
        "metric_provenance": rec.get("metric_provenance"),
        "quarantined_metrics": rec.get("quarantined_metrics"),
        "source": ("p158-ocr" if rec.get("ocr_engine")
                   else "nepse-p158-filing-pdf"),
        "trust_tier": "research_lineage_unadmitted",
        "admitted": False,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--extractions", required=True,
                    help="extract_p158_financials JSONL output")
    ap.add_argument("--out", required=True)
    ap.add_argument("--summary", required=True)
    args = ap.parse_args()

    priors = []
    rejected = {"not_extracted": 0, "missing_period": 0,
                "missing_unit": 0, "missing_growth_input": 0}
    for line in Path(args.extractions).read_text().splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec.get("status") != "extracted":
            rejected["not_extracted"] += 1
            continue
        if rec.get("unit_multiplier") is None:
            rejected["missing_unit"] += 1
            continue
        prior = to_prior(rec)
        if prior is None:
            fy, q = rec.get("bs_fiscal_year"), rec.get("reporting_quarter")
            cm = rec.get("canonical_metrics") or {}
            if not fy or not q:
                rejected["missing_period"] += 1
            else:
                rejected["missing_growth_input"] += 1
            continue
        priors.append(prior)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as fh:
        for p in priors:
            fh.write(json.dumps(p) + "\n")
    # per-symbol best prior: latest fiscal year, matching each obs period
    by_sym = {}
    for p in priors:
        by_sym.setdefault(p["symbol"], []).append(p)
    summary = {
        "prior_records": len(priors),
        "symbols": len(by_sym),
        "rejected": rejected,
        "by_symbol_periods": {
            s: sorted({p["reporting_period"] for p in ps})
            for s, ps in by_sym.items()},
        "output": str(out),
    }
    Path(args.summary).write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: v for k, v in summary.items()
                      if k != "by_symbol_periods"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

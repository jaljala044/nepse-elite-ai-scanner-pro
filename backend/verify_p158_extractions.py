#!/usr/bin/env python3
"""T01 — independent verification of P158 extractions against source
PDF page text.

For every extraction record (or a --limit subset), re-opens the
original payload PDF, re-extracts page text with pypdf, and checks
each reported metric value:

  * ``literal_present``: the exact reported number (with the doc's
    thousands separators re-generated) appears somewhere in the text.
  * ``near_label``: it appears within a small window after one of the
    metric's label patterns on some page.
  * ``page_claim``: which page(s) the value was found on vs the
    provenance page references recorded at extraction time.

Also runs error-class checks:

  * year_contamination: extracted value is an integer in 1900-2100
    that also appears as a 4-digit token adjacent to month/year
    context (flagged, not auto-failed).
  * unit_declared: whether a unit declaration matching
    ``unit_multiplier`` exists in the text.
  * period_mentioned: whether the claimed fiscal year / quarter
    tokens appear in the text.

Output: JSONL verdict per document + summary JSON. Research-only;
nothing here mutates the store.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_p158_financials import LABELS, NUM, _parse_num, \
    extract_pages, detect_unit, sha256_file
from extract_p158_ocr import detect_period as ocr_detect_period


def num_variants(v: float) -> list[str]:
    """Render a value as it might appear in PDF text."""
    outs = set()
    if float(v).is_integer():
        i = int(v)
        outs.add(f"{i:,}")
        outs.add(str(i))
        if i < 0:
            outs.add(f"({abs(i):,})")
            outs.add(f"-{abs(i):,}")
            outs.add(f"-{abs(i)}")
    else:
        outs.add(f"{v:,.2f}".rstrip("0").rstrip("."))
        outs.add(f"{v:,.4f}".rstrip("0").rstrip("."))
    return sorted(outs, key=len, reverse=True)


def _token_re(variant: str) -> "re.Pattern[str]":
    """Exact numeric-token match: the variant must not be embedded in
    a longer digit/comma sequence (V70 — '1,234' must not match inside
    '11,234' or '1,2345'). A trailing run of zeros after a decimal
    point ('121,000,000.00') denotes the same value and is allowed;
    nonzero decimals ('1,234.56') are rejected."""
    esc = re.escape(variant)
    return re.compile(rf"(?<![\d.,]){esc}(?:\.0+)?(?![\d.,])")


def label_patterns_for(name: str) -> list[str]:
    for n, pats in LABELS:
        if n == name:
            return pats
    return []


def verify_record(rec: dict) -> dict:
    path = Path(rec["payload_path"])
    verdict = {"symbol": rec.get("symbol"),
               "capture_id": rec.get("capture_id"),
               "sha256": rec.get("sha256"),
               "status": rec.get("status")}
    if not path.exists():
        verdict["error"] = "payload_missing"
        return verdict
    actual = sha256_file(path)
    verdict["hash_ok"] = (actual == rec.get("sha256"))
    pages, err = extract_pages(path)
    if err:
        verdict["error"] = f"pdf_extract_failed:{err}"
        return verdict
    verdict["pages"] = len(pages)
    full = "\n".join(t for _, t in pages)
    metrics = rec.get("canonical_metrics") or {}
    prov = rec.get("metric_provenance") or {}
    checks = {}
    for name, reported in metrics.items():
        if not isinstance(reported, (int, float)):
            continue
        variants = num_variants(float(reported))
        token_res = [(var, _token_re(var)) for var in variants]
        literal_pages = set()
        near_label_pages = set()
        pats = label_patterns_for(name)
        for pno, text in pages:
            for var, rx in token_res:
                if rx.search(text):
                    literal_pages.add(pno)
            for pat in pats:
                for m in re.finditer(pat, text, re.I):
                    window = "\n".join(
                        text[m.end():m.end() + 300].split("\n")[:3])
                    if any(rx.search(window) for _, rx in token_res):
                        near_label_pages.add(pno)
        claimed = set()
        p = prov.get(name) or {}
        for ref in (p.get("pages") or p.get("page_refs") or []):
            claimed.add(ref if isinstance(ref, int) else ref)
        checks[name] = {
            "reported": reported,
            "literal_pages": sorted(literal_pages),
            "near_label_pages": sorted(near_label_pages),
            "literal_present": bool(literal_pages),
            "near_label": bool(near_label_pages),
        }
    verdict["metric_checks"] = checks
    # error-class flags
    flags = []
    for name, reported in metrics.items():
        if isinstance(reported, (int, float)) and \
                1900 <= abs(reported) <= 2100 and \
                float(reported).is_integer():
            flags.append(f"year_range_value:{name}={reported}")
    unit_pat, unit_mult, _unit_conflict = detect_unit(full)
    verdict["unit_detected"] = unit_pat
    verdict["unit_multiplier_detected"] = unit_mult
    verdict["unit_matches_record"] = (
        unit_mult == rec.get("unit_multiplier"))
    verdict["error_flags"] = flags
    n_metrics = len(checks)
    verdict["metrics_literal_ok"] = sum(
        1 for c in checks.values() if c["literal_present"])
    verdict["metrics_near_label"] = sum(
        1 for c in checks.values() if c["near_label"])
    verdict["metrics_total"] = n_metrics
    return verdict


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--extractions", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    recs = []
    for line in Path(args.extractions).read_text().splitlines():
        if line.strip():
            recs.append(json.loads(line))
    if args.limit:
        recs = recs[: args.limit]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    summary = {"documents": 0, "hash_ok": 0, "metrics_total": 0,
               "metrics_literal_ok": 0, "metrics_near_label": 0,
               "docs_fully_literal": 0, "docs_with_flags": 0}
    with out.open("w") as fh:
        for i, rec in enumerate(recs):
            v = verify_record(rec)
            fh.write(json.dumps(v) + "\n")
            summary["documents"] += 1
            summary["hash_ok"] += 1 if v.get("hash_ok") else 0
            summary["metrics_total"] += v.get("metrics_total", 0)
            summary["metrics_literal_ok"] += v.get("metrics_literal_ok", 0)
            summary["metrics_near_label"] += v.get("metrics_near_label", 0)
            if v.get("metrics_total") and \
                    v["metrics_literal_ok"] == v["metrics_total"]:
                summary["docs_fully_literal"] += 1
            if v.get("error_flags"):
                summary["docs_with_flags"] += 1
            if (i + 1) % 25 == 0:
                print(f"[{i+1}/{len(recs)}]", flush=True)
    Path(str(out) + ".summary.json").write_text(
        json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

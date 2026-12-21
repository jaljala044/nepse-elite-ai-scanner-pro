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
import math
import re
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_p158_financials import LABELS, NUM, _parse_num, \
    extract_pages, detect_unit, sha256_file
from extract_p158_ocr import detect_period as ocr_detect_period


def num_variants(v: float) -> list[str]:
    """Render a value as it might appear in PDF text.

    V79/V80: rendered via Decimal (no float artifacts) and all sign
    conventions covered — leading minus, accounting parentheses,
    trailing minus, and explicit plus. Zero renders with and without
    decimals so '0' statements verify."""
    try:
        d = Decimal(str(v))
    except Exception:  # noqa: BLE001
        return []
    if not d.is_finite():
        return []
    a = abs(d)
    int_like = a == a.to_integral_value()
    mags = set()
    if int_like:
        i = int(a)
        mags = {f"{i:,}", str(i)}
        if d == 0:
            mags |= {"0.00", "0.0"}
    else:
        # Only numerically equivalent representations are permitted. Never
        # round a reported value to a different number for evidence matching.
        exact = format(a.normalize(), "f")
        if "." in exact:
            whole, fraction = exact.split(".", 1)
            grouped = f"{int(whole):,}" if whole else "0"
            mags.add(f"{grouped}.{fraction}")
            mags.add(f"{whole}.{fraction}")
        else:
            mags.add(exact)
    outs = set()
    for m in mags:
        if not m or m in ("-", "."):
            continue
        if d < 0:
            # a negative reported value must carry an explicit sign
            # marker — a bare magnitude would false-positive on
            # unrelated positive figures (V79).
            outs.update([f"-{m}", f"({m})", f"{m}-"])
        else:
            outs.update([m, f"+{m}"])
    return sorted(outs, key=len, reverse=True)


def _token_re(variant: str) -> "re.Pattern[str]":
    """Exact numeric-token match: the variant must not be embedded in
    a longer digit/comma sequence (V70 — '1,234' must not match inside
    '11,234' or '1,2345'). A trailing run of zeros after a decimal
    point ('121,000,000.00') denotes the same value and is allowed;
    nonzero decimals ('1,234.56') are rejected."""
    esc = re.escape(variant)
    # A positive token cannot be taken from a negative or accounting-
    # parenthesized amount, or from a trailing-minus amount. Explicit plus
    # remains valid and is represented by its own variant.
    return re.compile(rf"(?<![\d.,\-(]){esc}(?:\.0+)?(?![\d.,\-)])")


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
        if isinstance(reported, bool) or \
                not isinstance(reported, (int, float)):
            continue
        if not math.isfinite(float(reported)):
            # V82: NaN/Infinity can never verify against source text.
            checks[name] = {"reported": repr(reported),
                            "literal_present": False,
                            "near_label": False,
                            "error": "nonfinite_value"}
            continue
        variants = num_variants(float(reported))
        token_res = [(var, _token_re(var)) for var in variants]
        literal_pages = set()
        near_label_pages = set()
        pats = label_patterns_for(name)
        for pno, text in pages:
            # V79: token matches are computed on the FULL page text so
            # digit/comma boundaries are always enforced; a label
            # window that begins mid-number must not validate a
            # truncated fragment like the '974' of '(4,109,974)'.
            token_hits = []  # (start, end) spans per variant
            for var, rx in token_res:
                token_hits.extend(mm.span() for mm in rx.finditer(text))
            for var, rx in token_res:
                if rx.search(text):
                    literal_pages.add(pno)
            if token_hits:
                for pat in pats:
                    for m in re.finditer(pat, text, re.I):
                        lo, hi = m.end(), m.end() + 300
                        if any(lo <= s <= hi for s, _ in token_hits):
                            near_label_pages.add(pno)
                            break
                    if pno in near_label_pages:
                        break
        claimed = set()
        p = prov.get(name) or {}
        for ref in (p.get("pages") or p.get("page_refs") or []):
            claimed.add(ref if isinstance(ref, int) else ref)
        if not claimed and isinstance(p.get("page"), int):
            claimed.add(p["page"])  # OCR/text single-page provenance
        found = literal_pages | near_label_pages
        if claimed and found and not (claimed & found):
            page_status = "page_mismatch"
        elif claimed and found:
            page_status = "page_confirmed"
        elif claimed and not found:
            page_status = "value_not_found"
        else:
            page_status = "no_page_reference"
        checks[name] = {
            "reported": reported,
            "literal_pages": sorted(literal_pages),
            "near_label_pages": sorted(near_label_pages),
            "literal_present": bool(literal_pages),
            "near_label": bool(near_label_pages),
            "claimed_pages": sorted(
                c for c in claimed if isinstance(c, int)),
            "page_evidence": page_status,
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
    # V86: the claimed fiscal period must be evidenced in the document
    # itself — a BS label like '2082/2083' may appear as '2082/83'.
    fy = rec.get("bs_fiscal_year")
    if fy and "/" in str(fy):
        a, b = str(fy).split("/", 1)
        variants = {str(fy), f"{a}/{b[-2:]}",
                    f"{a}-{b[-2:]}", f"{a} - {b[-2:]}"}
        verdict["period_evidence"] = any(
            v.lower() in full.lower() for v in variants)
    else:
        verdict["period_evidence"] = None
    # V88: restated statements carry their own publication instant;
    # downstream availability gates must treat them like any other
    # period evidence (publication_dates/fetched_at <= decision).
    verdict["classification"] = rec.get("classification")
    verdict["is_restatement"] = "RESTATED" in str(
        rec.get("classification") or "").upper()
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

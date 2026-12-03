#!/usr/bin/env python3
"""OCR + extract financial metrics from image-only P158 filings (T02).

Uses macOS Vision OCR (Agent 4's ``cdsc_pdf_ocr.swift`` — zero-cost,
local, no paid services) to rasterize scanned PDFs, then extracts
reported figures with conservative rules plus OCR-specific handling:

  * Reporting period is read from the document text itself
    ("1st Quarter Ending F/Y 2082/83") — NEPSE metadata fiscal_year
    is only a cross-check hint. BS-style years (>=2050) are kept
    as-is; AD-style years are converted (+57).
  * Statement tables carry "This Quarter/Year" then comparative
    columns; the FIRST numeric value after a label is the
    current-period figure. All distinct candidate values are
    preserved in provenance for audit.
  * Selection rule: first occurrence in document order wins
    (statements present headline figures before notes/attribution
    sections); every alternate value is recorded under
    ``alternates`` so T01 review can flag wrong-row picks.
  * Per-share metrics (EPS, BVPS) accept small magnitudes.
  * Units are read from "Fig. in NPR '000" style declarations.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_p158_financials import (LABELS, NUM, _parse_num,
                                     sha256_file)

OCR_SWIFT = ("/Users/mac/Desktop/Nepse Elite V3.01/"
             "Nepse-master-data/tools/cdsc_pdf_ocr.swift")
DPI = "200"

# Extra leading patterns tried before the shared LABELS patterns.
OCR_EXTRA = {
    "net_profit": [r"profit\s+for\s+the\s+period",
                   r"profit\s*/\s*\(?loss\)?\s+for\s+the\s+period",
                   r"net\s+profit(?:\s+after\s+tax)?",
                   r"profit\s+after\s+tax"],
    "total_operating_income": [r"net\s+interest\s+income",
                               r"total\s+operating\s+income",
                               r"total\s+income"],
    "eps": [r"basic\s+earnings\s+per\s+share",
            r"earnings\s+per\s+share"],
    "book_value_per_share": [r"book\s+value\s+per\s+share",
                             r"net\s+worth\s+per\s+share"],
    "paid_up_capital": [r"paid[\s-]?up\s+capital",
                        r"share\s+capital"],
}
# Metrics whose legitimate values are small (per-share figures).
SMALL_OK = {"eps", "book_value_per_share", "cash_dividend",
            "bonus_shares"}

_QW = r"(first|1st|second|2nd|third|3rd|fourth|4th)"
_MON = (r"(Baisakh|Jestha|Ashadh|Ashad|Shrawan|Bhadra|Bhadau|"
        r"Ashwin|Asoj|Kartik|Mangsir|Poush|Magh|Falgun|Chaitra)")
PERIOD_RES = [
    # (regex, kind): q_fy -> (qword, fy_a, fy_b); fy_q -> (fy_a, fy_b,
    # qword); q_month/at_month -> (day, month, year)
    (re.compile(_QW + r"\s+Quarter\s+Ending\s+F/?Y?\s*"
                r"(\d{4})/(\d{2,4})", re.I), "q_fy"),
    (re.compile(_QW + r"\s+[Qq]uarter[^\n]{0,60}?(?:F/?Y|FY)\s*"
                r"(\d{4})/(\d{2,4})", re.I), "q_fy"),
    (re.compile(r"(?:F/?Y|FY)\s*(\d{4})/(\d{2,4})[^\n]{0,60}?"
                + _QW + r"\s+[Qq]uarter", re.I), "fy_q"),
    (re.compile(r"[Qq]uarter\s+ended[^\n]{0,40}?\d{1,2}"
                r"(?:st|nd|rd|th)?\s+" + _MON + r"\s*,?\s*(\d{4})", re.I),
     "q_month"),
    (re.compile(r"[Aa]s\s+at[^\n]{0,30}?\d{1,2}(?:st|nd|rd|th)?\s+"
                + _MON + r"\s*,?\s*(\d{4})", re.I), "at_month"),
]
# Quarter-end month -> reporting quarter (only canonical quarter-end
# months are mapped; anything else stays unknown rather than guessed).
MONTH_Q = {"ashwin": 1, "asoj": 1, "mangsir": 2, "falgun": 3,
           "chaitra": 4}
QWORD = {"1st": 1, "2nd": 2, "3rd": 3, "4th": 4,
         "first": 1, "second": 2, "third": 3, "fourth": 4}

OCR_UNIT_HINTS = [
    (re.compile(r"fig\.?\s*\.?\s*in\s+(?:npr|nr|rs\.?|nepali\s+rupees?)"
                r"[^\n]{0,15}?'?0{3}\b", re.I), 1e3),
    (re.compile(r"in\s+nepali\s+rupees?[^\n]{0,15}?'?0{3}\b", re.I), 1e3),
    (re.compile(r"in\s+nepali\s+rupees?[^\n]{0,15}?\blacs?\b|lakhs?", re.I), 1e5),
    (re.compile(r"in\s+nepali\s+rupees?[^\n]{0,15}?\bmillions?\b", re.I), 1e6),
    (re.compile(r"in\s+'?0{3}\b|in\s+thousands?\b", re.I), 1e3),
    (re.compile(r"in\s+lacs?\b|in\s+lakhs?\b", re.I), 1e5),
    (re.compile(r"in\s+millions?\b", re.I), 1e6),
]


def run_ocr(pdf_path: Path, out_dir: Path) -> tuple[str | None, int]:
    if (out_dir / "ocr_result.json").exists():
        try:
            res = json.loads((out_dir / "ocr_result.json").read_text())
            n = res.get("page_count") or len(
                list(out_dir.glob("page_*.txt")))
            return None, int(n)
        except Exception:  # noqa: BLE001
            pass
    out_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["swift", OCR_SWIFT, str(pdf_path), str(out_dir), DPI],
        capture_output=True, text=True, timeout=1800)
    if proc.returncode != 0:
        return (proc.stderr or proc.stdout)[-400:], 0
    return None, len(list(out_dir.glob("page_*.txt")))


def ocr_text(out_dir: Path) -> str:
    parts = []
    for p in sorted(out_dir.glob("page_*.txt")):
        try:
            parts.append(p.read_text(errors="replace"))
        except Exception:  # noqa: BLE001
            pass
    return "\n".join(parts)


def _bs_year(a: int, b: int) -> str:
    """Normalize '2082/83' or AD '2025/26' to '2082/2083'."""
    if a >= 2050:  # already a BS year label
        return f"{a}/{b if b > 99 else b + 2000}"
    second = (b if b > 99 else b) + 57
    if second < 1000:
        second += 2000
    return f"{a + 57}/{second}"


def _bs_fy_str(a: int, b: int) -> str:
    """Normalize '2082/83' or AD '2025/26' to '2082/2083'."""
    if a >= 2050:  # already a BS year label
        second = b if b > 99 else b + 2000
        return f"{a}/{second}"
    second = (b if b > 99 else b) + 57
    if second < 1000:
        second += 2000
    return f"{a + 57}/{second}"


_MONTH_IDX = {"baisakh": 0, "jestha": 1, "ashadh": 2, "ashad": 2,
              "shrawan": 3, "bhadra": 4, "bhadau": 4, "ashwin": 5,
              "asoj": 5, "kartik": 6, "mangsir": 7, "poush": 8,
              "magh": 9, "falgun": 10, "chaitra": 11}


def _bs_year_at(year: int, month: str, tail: str = "") -> str | None:
    """Fiscal year containing a BS month-date.

    Ashwin/Asoj (month idx 5) is unambiguous: 'Ashwin 2082' ->
    FY 2082/2083. For later quarter-end months the BS month-year alone
    cannot fix the FY boundary, so an AD date in the following text
    (e.g. "(17 October, 2025)") is required; FY start = AD year+57
    when the AD month is >= April else AD year+56."""
    low = month.lower()
    if low in ("ashwin", "asoj") and year >= 2050:
        return _bs_fy_str(year, year + 1)
    m = re.search(r"\(\s*\d{1,2}\s+[A-Za-z]+,\s*(\d{4})\s*\)", tail)
    if m:
        ad = int(m.group(1))
        # BS FY start year = AD fiscal-year start + 57; fiscal year
        # starts in April, so dates Jan-Mar belong to prior FY.
        ad_month = re.search(r"\(\s*\d{1,2}\s+([A-Za-z]+),", tail)
        mon_name = (ad_month.group(1).lower() if ad_month else "")
        fy_start_ad = ad if mon_name in (
            "april", "may", "june", "july", "august", "september",
            "october", "november", "december") else ad - 1
        return _bs_fy_str(fy_start_ad + 57, fy_start_ad + 58)
    return None


def detect_period(text: str) -> dict:
    head = text[:20000]
    for pat, kind in PERIOD_RES:
        m = pat.search(head)
        if not m:
            continue
        g = m.groups()
        if kind == "q_fy":
            qword, fy_a, fy_b = g[0], int(g[1]), int(g[2])
            q = next((v for k, v in QWORD.items()
                      if qword.lower().startswith(k)), None)
            if q is None:
                continue
            return {"bs_fiscal_year": _bs_fy_str(fy_a, fy_b),
                    "reporting_quarter": q, "period_text": m.group(0)}
        if kind == "fy_q":
            fy_a, fy_b, qword = int(g[0]), int(g[1]), g[2]
            q = next((v for k, v in QWORD.items()
                      if qword.lower().startswith(k)), None)
            if q is None:
                continue
            return {"bs_fiscal_year": _bs_fy_str(fy_a, fy_b),
                    "reporting_quarter": q, "period_text": m.group(0)}
        # q_month / at_month: groups are (month, year)
        mon, yr = g[0], int(g[1])
        q = MONTH_Q.get(mon.lower())
        if q is None:
            continue
        bs = _bs_year_at(yr, mon, text[m.end():m.end() + 200])
        if bs is None:
            continue
        return {"bs_fiscal_year": bs,
                "reporting_quarter": q, "period_text": m.group(0)}
    return {"bs_fiscal_year": None, "reporting_quarter": None,
            "period_text": None}


def detect_unit(text: str) -> tuple[str | None, float | None]:
    counts = {}
    for pat, mult in OCR_UNIT_HINTS:
        n = len(pat.findall(text))
        if n:
            counts[pat.pattern] = (n, mult)
    if not counts:
        return None, None
    best = max(counts.items(), key=lambda kv: kv[1][0])
    return best[0], best[1][1]


def first_value_candidates(text: str, patterns: list[str],
                           small_ok: bool) -> list[dict]:
    """First numeric value after each label occurrence (current-period
    column). Returns candidates in document order."""
    out = []
    for pat in patterns:
        for m in re.finditer(pat, text, re.I):
            window = "\n".join(
                text[m.end():m.end() + 300].split("\n")[:3])
            vals = []
            for nm in re.finditer(NUM, window):
                v = _parse_num(nm.group(0))
                if v is None:
                    continue
                if 1900 <= abs(v) <= 2100 and float(v).is_integer():
                    continue
                if (abs(v) >= 100 or v == 0 or
                        (small_ok and 0 < abs(v) < 100)):
                    vals.append(v)
                if len(vals) >= 6:
                    break
            if vals:
                out.append({"value": vals[0], "row_values": vals})
            if len(out) >= 40:
                return out
        if out:
            break
    return out


def extract_ocr_document(doc: dict, work_root: Path) -> dict:
    path = Path(doc["payload_path"])
    rec = {k: doc.get(k) for k in
           ("symbol", "capture_id", "isin", "fiscal_year",
            "effective_date", "sha256", "byte_size", "payload_path",
            "classification")}
    rec["source_sha256"] = doc.get("sha256")
    rec["retrieved_at"] = doc.get("retrieved_at")
    if not path.exists():
        rec["status"] = "payload_missing"
        return rec
    actual = sha256_file(path)
    rec["payload_sha256_actual"] = actual
    if actual != doc.get("sha256"):
        rec["status"] = "hash_mismatch"
        return rec
    out_dir = work_root / doc["capture_id"]
    err, pages = run_ocr(path, out_dir)
    if err:
        rec["status"] = "ocr_failed"
        rec["error"] = err
        return rec
    text = ocr_text(out_dir)
    rec["ocr_pages"] = pages
    rec["ocr_text_chars"] = len(text)
    if len(text.strip()) < 200:
        rec["status"] = "ocr_empty"
        return rec
    rec.update(detect_period(text))
    unit_pat, unit_mult = detect_unit(text)
    rec["unit_hint"] = unit_pat
    rec["unit_multiplier"] = unit_mult
    unit_source = "text" if unit_mult else None
    low = text.lower()
    rec["statement_basis_hint"] = (
        "consolidated" if "consolidated" in low else
        "standalone" if "standalone" in low else "unspecified")
    metrics, provenance = {}, {}
    for name, pats in LABELS:
        pats = OCR_EXTRA.get(name, []) + pats
        cands = first_value_candidates(text, pats,
                                       name in SMALL_OK)
        if not cands:
            continue
        alternates = sorted({round(c["value"], 4) for c in cands})
        metrics[name] = cands[0]["value"]
        provenance[name] = {
            "status": "ocr_extracted",
            "selection": "first_occurrence_document_order",
            "value": cands[0]["value"],
            "row_values": cands[0]["row_values"],
            "alternates": alternates[1:8],
            "occurrences": len(cands),
        }
    # Magnitude-based unit inference when the declaration is
    # unreadable: pick the multiplier placing balance-sheet magnitudes
    # in a plausible absolute NPR range, requiring metric agreement.
    if unit_mult is None and metrics:
        votes = {}
        for mk in ("paid_up_capital", "total_assets", "total_equity",
                   "total_liabilities"):
            v = metrics.get(mk)
            if not isinstance(v, (int, float)) or v == 0:
                continue
            for mult in (1e3, 1e5, 1e6, 1.0):
                if 1e7 <= abs(v) * mult <= 1e12:
                    votes[mult] = votes.get(mult, 0) + 1
        if votes:
            best = max(votes.items(), key=lambda kv: kv[1])
            if best[1] >= 2 or len(votes) == 1:
                unit_mult = best[0]
                rec["unit_multiplier"] = unit_mult
                rec["unit_hint"] = f"inferred_magnitude_{int(unit_mult)}"
                unit_source = "magnitude_inference"
    rec["unit_source"] = unit_source
    # Plausibility screen: OCR garbage produces absurd magnitudes.
    # Per-share metrics above 100,000 are almost certainly wrong-row
    # picks; money metrics with fractional parts in '000-unit docs
    # are flagged but kept (some reporters do print decimals).
    suspect = {}
    for name in list(metrics):
        v = metrics[name]
        if name in SMALL_OK and abs(v) > 100000:
            suspect[name] = {"dropped_value": v,
                             "reason": "implausible_magnitude"}
            del metrics[name]
            provenance.pop(name, None)
        elif name not in SMALL_OK and isinstance(v, float) and \
                not v.is_integer() and unit_mult == 1e3:
            suspect[name] = {"flag": "non_integer_in_000_unit",
                             "value": v}
    rec["suspect_metrics"] = suspect or None
    rec["canonical_metrics"] = metrics
    rec["metric_provenance"] = provenance
    rec["status"] = "extracted" if metrics else "no_metrics_found"
    rec["ocr_engine"] = "macos_vision_vnrecognizetextrequest"
    return rec


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--worklist", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ocr-root", required=True)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    docs = json.loads(Path(args.worklist).read_text())
    if args.limit:
        docs = docs[: args.limit]
    work_root = Path(args.ocr_root)
    results, counts = [], {}
    for i, doc in enumerate(docs):
        rec = extract_ocr_document(doc, work_root)
        results.append(rec)
        counts[rec.get("status", "?")] = \
            counts.get(rec.get("status", "?"), 0) + 1
        print(f"[{i+1}/{len(docs)}] {rec.get('symbol')} "
              f"{rec.get('status')} "
              f"metrics={len(rec.get('canonical_metrics') or {})}",
              flush=True)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as fh:
        for r in results:
            fh.write(json.dumps(r) + "\n")
    summary = {"documents_processed": len(results),
               "status_counts": counts,
               "with_metrics": sum(
                   1 for r in results if r.get("canonical_metrics")),
               "output": str(out)}
    Path(str(out) + ".summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

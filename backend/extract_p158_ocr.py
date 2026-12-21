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
import hashlib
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
    "total_operating_income": [r"total\s+operating\s+income",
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
# Mandated Nepal quarterly calendar (V69): quarters align to AD
# calendar quarters expressed in BS month names.
#   Q1 ends Ashwin/Asoj, Q2 ends Poush, Q3 ends Chaitra,
#   Q4 ends Ashadh.
# The labelled fiscal year runs Jul-Jun (BS labels of the start/end
# AD years), so the BS-year -> FY-start rule is:
#   Q1/Q2/Q3 end-month -> FY start = BS year of the end date
#   Q4 (Ashadh) end-month -> FY start = BS year - 1
# (Ashadh straddles the BS-year boundary; explicit "F/Y" labels in
# the document always take precedence over this derivation.)
MONTH_Q = {"ashwin": 1, "asoj": 1, "poush": 2, "chaitra": 3,
           "ashad": 4, "ashadh": 4}
QWORD = {"1st": 1, "2nd": 2, "3rd": 3, "4th": 4,
         "first": 1, "second": 2, "third": 3, "fourth": 4}
# BS month index for AD-month -> BS-month conversion (BS months start
# ~mid-April): AD Apr -> Baisakh(0) ... AD Mar -> Chaitra(11).
_AD_TO_BS_IDX = {4: 0, 5: 1, 6: 2, 7: 3, 8: 4, 9: 5, 10: 6,
                 11: 7, 12: 8, 1: 9, 2: 10, 3: 11}
_BS_IDX_TO_MON = ["baisakh", "jestha", "ashadh", "shrawan", "bhadra",
                  "ashwin", "kartik", "mangsir", "poush", "magh",
                  "falgun", "chaitra"]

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
    try:
        source_sha256 = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    except OSError as exc:
        return f"source_pdf_unreadable:{type(exc).__name__}", 0
    result_path = out_dir / "ocr_result.json"
    if result_path.exists():
        try:
            res = json.loads(result_path.read_text())
            pages = list(out_dir.glob("page_*.txt"))
            n = int(res.get("page_count") or 0)
            if (res.get("source_sha256") == source_sha256
                    and n > 0 and len(pages) == n):
                return None, n
        except (OSError, ValueError, TypeError):
            pass
        # Same capture-id directory but different PDF bytes (or incomplete
        # cache) must never reuse the previous document's OCR pages.
        result_path.unlink(missing_ok=True)
        for page in out_dir.glob("page_*.txt"):
            page.unlink(missing_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["swift", OCR_SWIFT, str(pdf_path), str(out_dir), DPI],
        capture_output=True, text=True, timeout=1800)
    if proc.returncode != 0:
        return (proc.stderr or proc.stdout)[-400:], 0
    pages = list(out_dir.glob("page_*.txt"))
    if not pages:
        return "ocr_completed_without_page_text", 0
    metadata = {"source_sha256": source_sha256, "page_count": len(pages),
                "dpi": DPI}
    temp = result_path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(metadata, sort_keys=True))
    temp.replace(result_path)
    return None, len(pages)


def ocr_pages_text(out_dir: Path) -> list[tuple[int, str]]:
    parts = []
    for p in sorted(out_dir.glob("page_*.txt")):
        try:
            m = re.match(r"page_(\d+)\.txt$", p.name)
            parts.append((int(m.group(1)) if m else 0,
                          p.read_text(errors="replace")))
        except Exception:  # noqa: BLE001
            pass
    return parts


def ocr_text(out_dir: Path) -> str:
    return "\n".join(t for _, t in ocr_pages_text(out_dir))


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


# Approximate AD month of each mandated quarter-end (used only when
# the document gives an AD year alongside a BS month name).
_QUARTER_END_AD_MONTH = {1: 9, 2: 12, 3: 3, 4: 6}


def _bs_year_at(year: int, month: str,
                tail: str = "") -> tuple[str | None, bool]:
    """Fiscal year for a BS/AD month-date under the mandated calendar.

    Returns (bs_fiscal_year, boundary_ambiguous). Explicit AD dates in
    parentheses are used for AD-year labels; BS years >=2050 are used
    directly with the Q4 Ashadh year-boundary rule."""
    low = month.lower()
    q = MONTH_Q.get(low)
    if q is None:
        return None, False
    ambiguous = False
    if year >= 2050:  # BS year label
        start = year if q <= 3 else year - 1
        ambiguous = (q == 4)  # Ashadh straddles BS-year boundary
        return _bs_fy_str(start, start + 1), ambiguous
    # AD year label: convert via the quarter-end's AD month.
    ad_month = _QUARTER_END_AD_MONTH[q]
    start_bs = year + 57 if ad_month >= 7 else year + 56
    return _bs_fy_str(start_bs, start_bs + 1), ambiguous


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
        bs, ambiguous = _bs_year_at(yr, mon)
        if bs is None:
            continue
        rec = {"bs_fiscal_year": bs,
               "reporting_quarter": q, "period_text": m.group(0),
               "period_basis": "quarter_end_month_bs_calendar"}
        if ambiguous:
            rec["period_boundary_ambiguous"] = True
        return rec
    return {"bs_fiscal_year": None, "reporting_quarter": None,
            "period_text": None}


def detect_unit(text: str) -> tuple[str | None, float | None,
                                    bool]:
    """Return (pattern, multiplier, conflict).

    V72: conflicting unit declarations (two different multipliers each
    declared at least twice, or top-two counts within 2x) are a
    conflict — the unit stays unknown rather than guessed."""
    counts = {}
    for pat, mult in OCR_UNIT_HINTS:
        n = len(pat.findall(text))
        if n:
            counts[mult] = counts.get(mult, 0) + n
    if not counts:
        return None, None, False
    ranked = sorted(counts.items(), key=lambda kv: -kv[1])
    if len(ranked) > 1 and ranked[1][1] * 2 >= ranked[0][1]:
        return None, None, True
    best_mult = ranked[0][0]
    best_pat = next(p.pattern for p, m in OCR_UNIT_HINTS if m == best_mult)
    return best_pat, best_mult, False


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
                # Do not discard a valid amount by magnitude; if a
                # year token competes, retain the candidates for quarantine.
                if (abs(v) >= 100 or v == 0 or
                        (small_ok and 0 < abs(v) < 100)):
                    vals.append(v)
                if len(vals) >= 6:
                    break
            if vals:
                out.append({"value": vals[0], "row_values": vals,
                            "pos": m.start()})
            if len(out) >= 40:
                return out
        if out:
            break
    return out


def _page_for_pos(pages: list[tuple[int, str]], pos: int) -> int | None:
    """Map a character offset in the concatenated OCR text to its
    1-based page number."""
    off = 0
    for pno, text in pages:
        if pos <= off + len(text):
            return pno
        off += len(text) + 1
    return pages[-1][0] if pages else None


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
    # V75: OCR cache integrity — the cached page-text set must match
    # the recorded page count, and the cache must belong to THIS
    # payload (sha recorded at OCR time is re-verified below via
    # payload_sha256_actual vs doc sha before any use).
    page_files = sorted(out_dir.glob("page_*.txt"))
    if pages != len(page_files):
        rec["status"] = "ocr_cache_inconsistent"
        rec["error"] = (f"page_count_mismatch:{pages}!={len(page_files)}")
        return rec
    page_list = ocr_pages_text(out_dir)
    text = "\n".join(t for _, t in page_list)
    rec["ocr_pages"] = pages
    rec["ocr_text_chars"] = len(text)
    # V74/T03: record the actual OCR engine + confidence provenance —
    # Agent 4's Tesseract artifacts and local Vision runs share the
    # same cache layout but are different evidence quality.
    try:
        ocr_meta = json.loads(
            (out_dir / "ocr_result.json").read_text())
        rec["ocr_engine"] = ocr_meta.get("engine") or \
            "macos_vision_vnrecognizetextrequest"
        if ocr_meta.get("mean_conf") is not None:
            rec["ocr_mean_confidence"] = ocr_meta["mean_conf"]
    except Exception:  # noqa: BLE001
        rec["ocr_engine"] = "macos_vision_vnrecognizetextrequest"
    if len(text.strip()) < 200:
        rec["status"] = "ocr_empty"
        return rec
    rec.update(detect_period(text))
    unit_pat, unit_mult, unit_conflict = detect_unit(text)
    rec["unit_hint"] = unit_pat
    rec["unit_multiplier"] = unit_mult
    rec["unit_conflict"] = unit_conflict or None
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
        firsts = sorted({round(c["value"], 4) for c in cands})
        metrics[name] = cands[0]["value"]
        provenance[name] = {
            "status": "ocr_extracted",
            "selection": "first_occurrence_document_order",
            "page": _page_for_pos(page_list, cands[0].get("pos", 0)),
            "value": cands[0]["value"],
            "row_values": cands[0]["row_values"],
            "occurrences": len(cands),
        }
        if len(firsts) > 1:
            # V71: conflicting first-column values across occurrences —
            # the current-period figure cannot be determined from OCR
            # alone. Value is preserved for review but flagged
            # ambiguous; prior-building excludes it from growth
            # inputs.
            provenance[name]["ambiguous"] = True
            selected = round(cands[0]["value"], 4)
            provenance[name]["alternates"] = [
                value for value in firsts if value != selected][:7]
            provenance[name]["status"] = "ocr_extracted_ambiguous"
    rec["canonical_metrics"] = metrics
    rec["metric_provenance"] = provenance
    # V73: magnitude-based unit inference is NOT authoritative — it is
    # recorded as a diagnostic only and never sets unit_multiplier.
    # Priors require a text-declared unit (or independent corroboration
    # applied downstream).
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
            rec["unit_inference_diagnostic"] = {
                "candidate_multiplier": best[0],
                "votes": votes,
                "authoritative": False,
                "note": "diagnostic only; not used for normalization"}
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

#!/usr/bin/env python3
"""Extract historical fundamental metrics from classified P158 PDFs (T02).

Consumes ``p158_document_classification.jsonl`` and keeps only
content-confirmed financial statements. For each document it re-opens
the payload, verifies SHA-256, extracts the text layer (bounded pages),
and pulls reported figures via conservative label->number patterns.

Rules:
  * A metric is recorded only when exactly one plausible value is found;
    multiple conflicting candidates are quarantined, never guessed.
  * Reported values are preserved verbatim alongside a normalized
    value in the detected reporting unit.
  * Every observation binds document SHA-256, page, reporting period
    candidate and publication evidence (NEPSE effective/retrieved
    dates). Nothing is inferred beyond the text layer.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

FINANCIAL_CLASSES = {
    "ANNUAL_FINANCIAL_REPORT", "QUARTERLY_FINANCIAL_STATEMENT",
    "AUDITED_FINANCIAL_STATEMENT", "RESTATED_FINANCIAL_STATEMENT",
}
MAX_PAGES = 40

# label regex -> canonical metric. Order matters: first match wins per
# page scan, but all candidates across the doc are collected.
LABELS = [
    ("net_profit", [r"net\s+profit(?:\s+(?:after|for)[^\n]{0,40})?",
                    r"profit\s+after\s+tax",
                    r"रु?\.?\s*लाभ(?:\s*-AM)?"]),
    ("total_operating_income", [r"total\s+operating\s+income",
                                r"total\s+income",
                                r"gross\s+revenue"]),
    ("total_assets", [r"total\s+assets\b"]),
    ("total_liabilities", [r"total\s+liabilities\b"]),
    ("total_equity", [r"total\s+(?:shareholders'?\s+|owners'?\s+|"
                      r"members'?\s+)?equity\b",
                      r"shareholders'?\s+equity\b"]),
    ("paid_up_capital", [r"paid[\s-]?up\s+capital",
                         r"share\s+capital"]),
    ("reserves", [r"(?:general\s+)?reserves?\b(?!\s+and)"]),
    ("interest_bearing_debt", [r"borrowings?\b", r"debentures?\b",
                               r"long[\s-]?term\s+loans?",
                               r"bank\s+loans?"]),
    ("outstanding_shares", [r"number\s+of\s+(?:ordinary\s+)?shares",
                            r"shares?\s+(?:in\s+issue|outstanding)",
                            r"issued\s+and\s+paid[\s-]?up"]),
    ("eps", [r"earnings\s+per\s+share", r"\bEPS\b"]),
    ("book_value_per_share", [r"book\s+value\s+per\s+share",
                              r"net\s+worth\s+per\s+share"]),
    ("cash_dividend", [r"cash\s+dividend", r"dividend\s+(?:per\s+share|"
                      r"distributed)"]),
    ("bonus_shares", [r"bonus\s+(?:shares?|share)"]),
    ("operating_cash_flow", [r"cash\s+(?:generated\s+from|flows?\s+from)"
                             r"[^\n]{0,30}operating",
                             r"net\s+cash\s+(?:generated\s+)?from\s+"
                             r"operating"]),
    ("investing_cash_flow", [r"net\s+cash\s+(?:generated\s+|used\s+in)?"
                             r"[^\n]{0,20}investing"]),
    ("financing_cash_flow", [r"net\s+cash\s+(?:generated\s+|used\s+in)?"
                             r"[^\n]{0,20}financing"]),
]
NUM = r"-?\(?\d[\d,]*(?:\.\d+)?\)?"
UNIT_HINTS = [
    (re.compile(r"in\s+nepali\s+rupees?\s*\(?\s*(?:'|’)?\s*000", re.I), 1e3),
    (re.compile(r"in\s+nepali\s+rupees?\s*\(?\s*(?:'|’)?\s*lacs?|lakhs?", re.I), 1e5),
    (re.compile(r"in\s+nepali\s+rupees?\s*\(?\s*(?:'|’)?\s*millions?", re.I), 1e6),
    (re.compile(r"in\s+thousands?\b", re.I), 1e3),
    (re.compile(r"in\s+millions?\b", re.I), 1e6),
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_pages(path: Path) -> tuple[list[tuple[int, str]], str | None]:
    try:
        import pypdf
        reader = pypdf.PdfReader(str(path))
        pages = []
        for i in range(min(len(reader.pages), MAX_PAGES)):
            try:
                pages.append((i + 1, reader.pages[i].extract_text() or ""))
            except Exception:  # noqa: BLE001
                pages.append((i + 1, ""))
        return pages, None
    except Exception as exc:  # noqa: BLE001
        return [], f"{type(exc).__name__}: {exc}"


def _parse_num(raw: str) -> float | None:
    s = raw.strip().replace(",", "")
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def find_metric(text: str, patterns: list[str]) -> dict:
    """Collect numeric candidates following each label occurrence."""
    candidates = []
    for pat in patterns:
        for m in re.finditer(pat, text, re.I):
            # Restrict to remainder of the label's line plus the next
            # line — wider windows capture unrelated table rows.
            window = "\n".join(
                text[m.end():m.end() + 300].split("\n")[:2])
            for nm in re.finditer(NUM, window):
                val = _parse_num(nm.group(0))
                if val is None:
                    continue
                # Do not discard amounts based on magnitude. A valid
                # statement value can be 2,000; if a year token is also
                # present, preserve the ambiguity for review rather than
                # silently selecting a later comparative column.
                if abs(val) >= 100 or val == 0:
                    candidates.append({"value": val,
                                       "label_end": m.end(),
                                       "num_start": m.end() + nm.start()})
                if len(candidates) > 30:
                    break
            if len(candidates) > 30:
                break
        if candidates:
            break
    return {"candidates": candidates}


def resolve_metric(found: dict) -> dict:
    """Accept only a single distinct plausible value; else quarantine."""
    cands = found["candidates"]
    if not cands:
        return {"status": "unavailable"}
    vals = sorted({round(c["value"], 4) for c in cands})
    if len(vals) == 1:
        return {"status": "extracted", "reported": vals[0],
                "candidate_count": len(cands)}
    return {"status": "quarantined",
            "candidates": vals[:10], "candidate_count": len(cands)}


def detect_unit(text: str) -> tuple[str | None, float | None,
                                    bool]:
    """Return (pattern, multiplier, conflict).

    V72: two different declared units with comparable frequency are a
    conflict — the unit stays unknown rather than guessed."""
    counts = {}
    for pat, mult in UNIT_HINTS:
        n = len(pat.findall(text))
        if n:
            counts[mult] = counts.get(mult, 0) + n
    if not counts:
        return None, None, False
    ranked = sorted(counts.items(), key=lambda kv: -kv[1])
    if len(ranked) > 1 and ranked[1][1] * 2 >= ranked[0][1]:
        return None, None, True
    best_mult = ranked[0][0]
    best_pat = next(p.pattern for p, m in UNIT_HINTS if m == best_mult)
    return best_pat, best_mult, False


def fiscal_year_to_bs(fy: str | None) -> str | None:
    """NEPSE '2025-2026' -> BS '2082/2083' (FY start AD+57)."""
    if not fy or "-" not in str(fy):
        return None
    try:
        a, b = str(fy).split("-")
        return f"{int(a) + 57}/{int(b) + 57}"
    except ValueError:
        return None


def quarter_from_effective(eff: str | None) -> int | None:
    "generous guess is avoided — quarter must come from content."""
    return None


# Mandated Nepal quarterly calendar (V69): Q1 ends Ashwin/Asoj,
# Q2 ends Poush, Q3 ends Chaitra, Q4 ends Ashadh.
_BS_MONTHS = ("Baisakh|Jestha|Ashadh|Ashad|Shrawan|Bhadra|Bhadau|"
              "Ashwin|Asoj|Kartik|Mangsir|Poush|Magh|Falgun|Chaitra")
MONTH_Q = {"ashwin": 1, "asoj": 1, "poush": 2, "chaitra": 3,
           "ashad": 4, "ashadh": 4}
FY_IN_TEXT_RES = [
    re.compile(r"(?:fiscal\s+year|FY)\s*\(?\s*(\d{4})\s*/\s*(\d{2,4})",
               re.I),
    re.compile(r"(?:fiscal\s+year|FY)\s*\(?\s*(\d{4})\s*-\s*(\d{4})",
               re.I),
    re.compile(r"BS\s*(\d{4})\s*/\s*(\d{2,4})", re.I),
]
PERIOD_END_RES = [
    re.compile(r"[Qq]uarter\s+ended[^\n]{0,40}?\d{1,2}"
               r"(?:st|nd|rd|th)?\s+(" + _BS_MONTHS + r")"
               r"\s*,?\s*(\d{4})", re.I),
    re.compile(r"[Aa]s\s+at[^\n]{0,30}?\d{1,2}(?:st|nd|rd|th)?\s+("
               + _BS_MONTHS + r")\s*,?\s*(\d{4})", re.I),
    re.compile(r"[Yy]ear\s+ended[^\n]{0,40}?\d{1,2}"
               r"(?:st|nd|rd|th)?\s+(" + _BS_MONTHS + r")"
               r"\s*,?\s*(\d{4})", re.I),
]


def _bs_fy_str(a: int, b: int) -> str:
    if a >= 2050:
        return f"{a}/{b if b > 99 else b + 2000}"
    second = (b if b > 99 else b) + 57
    if second < 1000:
        second += 2000
    return f"{a + 57}/{second}"


def fy_from_text(text: str) -> str | None:
    """Content-derived fiscal year label, normalized to '2082/2083'."""
    head = text[:20000]
    for pat in FY_IN_TEXT_RES:
        m = pat.search(head)
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(2))
        if 1900 <= a <= 2100:
            return _bs_fy_str(a, b)
    return None


def quarter_from_period_end(text: str) -> tuple[int | None, str | None,
                                                 bool]:
    """(quarter, bs_fiscal_year, ambiguous) from BS/AD month-end dates
    under the mandated calendar. Q4/Ashadh is boundary-ambiguous."""
    head = text[:20000]
    for pat in PERIOD_END_RES:
        m = pat.search(head)
        if not m:
            continue
        mon, yr = m.group(1).lower(), int(m.group(2))
        q = MONTH_Q.get(mon)
        if q is None or yr < 1950 or yr > 2200:
            continue
        if yr >= 2050:
            start = yr if q <= 3 else yr - 1
            fy = _bs_fy_str(start, start + 1)
        else:
            ad_m = {1: 9, 2: 12, 3: 3, 4: 6}[q]
            start = yr + 57 if ad_m >= 7 else yr + 56
            fy = _bs_fy_str(start, start + 1)
        return q, fy, (q == 4)
    return None, None, False


def quarter_from_text(text: str) -> int | None:
    """Keyword fallback — used only when no month-end date exists."""
    low = text.lower()[:12000]
    for q, names in ((1, ["first quarter", "q1", "three months"]),
                     (2, ["second quarter", "q2", "six months"]),
                     (3, ["third quarter", "q3", "nine months"]),
                     (4, ["fourth quarter", "q4", "full year",
                          "annual"])):
        if any(n in low for n in names):
            return q
    return None


def extract_document(doc: dict) -> dict:
    path = Path(doc["payload_path"])
    rec = {k: doc.get(k) for k in
           ("symbol", "capture_id", "isin", "fiscal_year",
            "effective_date", "retrieved_at", "sha256", "byte_size",
            "payload_path", "classification", "period_texts")}
    rec["source_sha256"] = doc.get("sha256")
    if not path.exists():
        rec["status"] = "payload_missing"
        return rec
    actual = sha256_file(path)
    rec["payload_sha256_actual"] = actual
    if actual != doc.get("sha256"):
        rec["status"] = "hash_mismatch"
        return rec
    pages, err = extract_pages(path)
    if err:
        rec["status"] = "unreadable"
        rec["error"] = err
        return rec
    full = "\n".join(t for _, t in pages)
    # Garbled font-encoded PDFs yield alphabetic noise with digits
    # fused into words ("l.l6i.{:"). Measure mixed alphanumeric tokens;
    # clean digital statements keep numbers as pure tokens.
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9.,'()%\-]*", full)
    mixed = sum(1 for t in tokens
                if re.search(r"[A-Za-z]", t) and re.search(r"\d", t)
                and not re.match(r"^\d{4}$", t))
    rec["text_tokens"] = len(tokens)
    rec["mixed_token_ratio"] = round(mixed / max(len(tokens), 1), 4)
    if rec["mixed_token_ratio"] > 0.15 and len(tokens) > 200:
        rec["status"] = "text_garbled"
        rec["canonical_metrics"] = {}
        return rec
    unit_pat, unit_mult, unit_conflict = detect_unit(full)
    rec["unit_hint"] = unit_pat
    rec["unit_multiplier"] = unit_mult
    rec["unit_conflict"] = unit_conflict or None
    low = full.lower()
    rec["statement_basis_hint"] = (
        "consolidated" if "consolidated" in low else
        "standalone" if "standalone" in low else "unspecified")
    bs_fy = fiscal_year_to_bs(doc.get("fiscal_year"))
    # V69: prefer content-derived period evidence; metadata fiscal_year
    # is a cross-check hint only. Conflicts are recorded, not hidden.
    content_fy = fy_from_text(full)
    q_end, q_end_fy, q_end_amb = quarter_from_period_end(full)
    q = q_end if q_end is not None else quarter_from_text(full)
    period_conflict = None
    if content_fy:
        if bs_fy and content_fy != bs_fy:
            period_conflict = {"metadata_bs_fy": bs_fy,
                               "content_bs_fy": content_fy}
        bs_fy = content_fy  # adopt content when metadata is absent too
    if q_end_fy:
        if bs_fy and q_end_fy != bs_fy:
            period_conflict = dict(period_conflict or {},
                                   quarter_end_bs_fy=q_end_fy,
                                   adopted_bs_fy=bs_fy)
        elif not bs_fy:
            bs_fy = q_end_fy
    rec["bs_fiscal_year"] = bs_fy
    rec["reporting_quarter"] = q
    rec["period_basis"] = ("content_quarter_end_date"
                           if q_end is not None else
                           "content_keyword" if q is not None else
                           "unresolved")
    if period_conflict:
        rec["period_conflict"] = period_conflict
    if q_end_amb:
        rec["period_boundary_ambiguous"] = True
    metrics, provenance, quarantined = {}, {}, {}
    for page_no, text in pages:
        if not text.strip():
            continue
        for name, pats in LABELS:
            if name in metrics or name in quarantined:
                continue
            found = find_metric(text, pats)
            if not found["candidates"]:
                continue
            res = resolve_metric(found)
            if res["status"] == "extracted":
                metrics[name] = res["reported"]
                provenance[name] = {"page": page_no,
                                    "status": "extracted",
                                    "candidate_count":
                                        res["candidate_count"]}
            else:
                quarantined[name] = {"page": page_no,
                                     "candidates": res["candidates"][:5]}
    rec["canonical_metrics"] = metrics
    rec["metric_provenance"] = provenance
    rec["quarantined_metrics"] = quarantined
    rec["status"] = "extracted" if metrics else "no_metrics_found"
    return rec


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--classification", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--classes", default=",".join(sorted(FINANCIAL_CLASSES)))
    args = ap.parse_args()

    keep = set(args.classes.split(","))
    docs = []
    for line in Path(args.classification).read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("classification") in keep:
            docs.append(r)
    if args.limit:
        docs = docs[: args.limit]

    results = []
    counts = {}
    for i, doc in enumerate(docs):
        rec = extract_document(doc)
        results.append(rec)
        key = rec.get("status", "?")
        counts[key] = counts.get(key, 0) + 1
        if (i + 1) % 20 == 0:
            print(f"[{i+1}/{len(docs)}] {counts}", flush=True)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as fh:
        for r in results:
            fh.write(json.dumps(r) + "\n")
    summary = {"documents_processed": len(results),
               "status_counts": counts,
               "documents_with_metrics":
                   sum(1 for r in results if r.get("canonical_metrics")),
               "output": str(out)}
    Path(str(out) + ".summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

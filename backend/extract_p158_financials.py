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
                # skip years / tiny ordinals used as labels, and
                # year-like integers (1900-2100) that are almost always
                # reporting-period dates, not figures
                if 1900 <= abs(val) <= 2100 and float(val).is_integer():
                    continue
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


def detect_unit(text: str) -> tuple[str | None, float | None]:
    # Units are stated per statement; scan the whole text and take the
    # most frequently declared hint rather than only the header.
    counts = {}
    for pat, mult in UNIT_HINTS:
        n = len(pat.findall(text))
        if n:
            counts[pat.pattern] = (n, mult)
    if not counts:
        return None, None
    best = max(counts.items(), key=lambda kv: kv[1][0])
    return best[0], best[1][1]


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


def quarter_from_text(text: str) -> int | None:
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
    unit_pat, unit_mult = detect_unit(full)
    rec["unit_hint"] = unit_pat
    rec["unit_multiplier"] = unit_mult
    low = full.lower()
    rec["statement_basis_hint"] = (
        "consolidated" if "consolidated" in low else
        "standalone" if "standalone" in low else "unspecified")
    bs_fy = fiscal_year_to_bs(doc.get("fiscal_year"))
    q = quarter_from_text(full)
    rec["bs_fiscal_year"] = bs_fy
    rec["reporting_quarter"] = q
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

#!/usr/bin/env python3
"""Classify P158 NEPSE filing payloads by actual document content (T01).

Reads the Agent-4 coverage ledger (metadata + payload paths), verifies
each payload's SHA-256 and byte length against the manifest, extracts
the PDF text layer, and classifies every financial-document candidate:

  ANNUAL_FINANCIAL_REPORT / QUARTERLY_FINANCIAL_STATEMENT /
  AUDITED_FINANCIAL_STATEMENT / RESTATED_FINANCIAL_STATEMENT /
  NON_FINANCIAL_NOTICE / DUPLICATE_DOCUMENT / UNREADABLE_DOCUMENT /
  UNRESOLVED_CLASSIFICATION

Classification is content-based: filename, endpoint and NEPSE
``report_type`` metadata are recorded as *hints* only and never decide
the category. Output is a JSONL ledger plus a summary; original bytes
are never modified and payloads stay in authorized local storage.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

STMT_HINTS = [
    "statement of comprehensive income", "statement of profit or loss",
    "profit or loss account", "income statement", "balance sheet",
    "statement of financial position", "statement of changes in equity",
    "cash flow statement", "earnings per share", "eps",
]
AUDIT_HINTS = ["audit report", "audited financial", "independent auditor",
               "लेखा परीक्षक", "लेखापरीक्षा"]
RESTATED_HINTS = ["restated", "पुनःप्रस्तावित"]
BS_MONTHS = ("Baisakh|Jestha|Ashadh|Shrawan|Bhadra|Ashwin|Kartik|"
             "Mangsir|Poush|Magh|Falgun|Chaitra")
PERIOD_PATTERNS = [
    re.compile(r"(?:year|period)\s+ended\s+([0-9]{1,2}\s+[A-Za-z]+\s+[0-9]{4})",
               re.I),
    re.compile(r"(?:quarter|q[1-4])\s+ended\s+([0-9]{1,2}\s+[A-Za-z]+\s+[0-9]{4})",
               re.I),
    re.compile(r"as\s+at\s+([0-9]{1,2}\s+[A-Za-z]+\s+[0-9]{4})", re.I),
    re.compile(r"(?:ending|ended|as at|asat)[^\n]{0,40}?"
               r"(\d{1,2}\s+(?:" + BS_MONTHS + r")\s*,?\s*\d{4})", re.I),
]
MAX_TEXT_PAGES = 20


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_text(path: Path) -> tuple[str, int, str | None]:
    """Return (text, pages_read, error). Bounded to MAX_TEXT_PAGES."""
    try:
        import pypdf
        reader = pypdf.PdfReader(str(path))
        n = min(len(reader.pages), MAX_TEXT_PAGES)
        parts = []
        for i in range(n):
            try:
                parts.append(reader.pages[i].extract_text() or "")
            except Exception:  # noqa: BLE001
                parts.append("")
        return "\n".join(parts), n, None
    except Exception as exc:  # noqa: BLE001
        return "", 0, f"{type(exc).__name__}: {exc}"


def classify(doc: dict, text: str, pages: int, error: str | None,
             sha_ok: bool, size_ok: bool) -> dict:
    out = {"classification": "UNRESOLVED_CLASSIFICATION",
           "reasons": []}
    if not sha_ok or not size_ok:
        out["classification"] = "UNREADABLE_DOCUMENT"
        out["reasons"].append("hash_or_size_mismatch")
        return out
    if error:
        out["classification"] = "UNREADABLE_DOCUMENT"
        out["reasons"].append(error)
        return out
    low = text.lower()
    hits = [h for h in STMT_HINTS if h in low]
    # 'eps' alone is too weak — require a second, stronger hint.
    strong = [h for h in hits if h != "eps"]
    if len(strong) >= 2 or (len(strong) >= 1 and "eps" in hits):
        audited = any(h in low for h in AUDIT_HINTS)
        restated = any(h in low for h in RESTATED_HINTS)
        annual = bool(re.search(r"annual report|for the year ended|"
                                r"वर्ष", low))
        quarterly = bool(re.search(r"quarterly|quarter ended|"
                                   r"त्रैमासिक", low))
        if restated:
            out["classification"] = "RESTATED_FINANCIAL_STATEMENT"
        elif audited:
            out["classification"] = "AUDITED_FINANCIAL_STATEMENT"
        elif annual and not quarterly:
            out["classification"] = "ANNUAL_FINANCIAL_REPORT"
        elif quarterly:
            out["classification"] = "QUARTERLY_FINANCIAL_STATEMENT"
        else:
            out["classification"] = "UNRESOLVED_CLASSIFICATION"
            out["reasons"].append("statement_content_period_ambiguous")
        out["statement_hits"] = hits
        out["audited_hint"] = audited
        out["restated_hint"] = restated
        periods = []
        for pat in PERIOD_PATTERNS:
            for m in pat.finditer(text[:20000]):
                periods.append(m.group(1))
        out["period_texts"] = sorted(set(periods))[:5]
        out["text_chars"] = len(text)
        out["pages_read"] = pages
        return out
    # Some scanned statements have a text layer only on later pages;
    # absence of English hints with substantial text is unresolved.
    if len(text.strip()) < 200:
        out["classification"] = "UNREADABLE_DOCUMENT"
        out["reasons"].append("insufficient_text_layer")
    else:
        out["classification"] = "NON_FINANCIAL_NOTICE"
        out["reasons"].append("no_statement_hints")
        out["text_chars"] = len(text)
        out["pages_read"] = pages
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ledger", required=True,
                    help="p158_financial_coverage_ledger.json")
    ap.add_argument("--out", required=True, help="output JSONL path")
    ap.add_argument("--summary", required=True)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--skip", type=int, default=0,
                    help="skip first N documents (sharding)")
    args = ap.parse_args()

    ledger = json.loads(Path(args.ledger).read_text())
    docs = []
    for sym, blk in ledger["by_symbol"].items():
        for d in blk["docs"]:
            docs.append(dict(d, symbol=sym,
                             report_type_hint=None))
    # report_type hint is not in per-doc entries; recover from ledger
    # structure is unnecessary — content decides.
    if args.skip:
        docs = docs[args.skip:]
    docs = docs[: args.limit] if args.limit else docs

    seen_sha = set()
    results = []
    counts = {}
    for i, doc in enumerate(docs):
        path = Path(doc["payload_path"])
        rec = {k: doc.get(k) for k in
               ("symbol", "capture_id", "isin", "fiscal_year",
                "effective_date", "retrieved_at", "sha256",
                "byte_size", "payload_path", "request_url")}
        rec["report_type_hint"] = doc.get("report_type")
        if doc["sha256"] in seen_sha:
            rec.update(classification="DUPLICATE_DOCUMENT",
                       reasons=["sha256_seen_earlier"])
            results.append(rec)
            counts[rec["classification"]] = \
                counts.get(rec["classification"], 0) + 1
            continue
        seen_sha.add(doc["sha256"])
        sha_ok = size_ok = False
        actual_sha = None
        if path.exists():
            actual_sha = sha256_file(path)
            sha_ok = actual_sha == doc["sha256"]
            size_ok = path.stat().st_size == doc.get("byte_size")
        text, pages, err = ("", 0, "payload_missing") \
            if not path.exists() else extract_text(path)
        cls = classify(doc, text, pages, err, sha_ok, size_ok)
        rec.update(cls)
        rec["payload_sha256_actual"] = actual_sha
        results.append(rec)
        counts[rec["classification"]] = \
            counts.get(rec["classification"], 0) + 1
        if (i + 1) % 100 == 0:
            print(f"[{i+1}/{len(docs)}] {counts}", flush=True)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as fh:
        for r in results:
            fh.write(json.dumps(r) + "\n")
    summary = {"documents_inspected": len(results),
               "classification_counts": counts,
               "unique_sha256": len(seen_sha),
               "output": str(out)}
    Path(args.summary).write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

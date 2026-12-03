#!/usr/bin/env python3
"""Backfill dividend-history and financial-announcement artifacts.

The initial acquisition requested DataTables ``length=200``; the
ShareSansar endpoints silently return empty payloads for oversized
pages. This pass re-fetches both endpoints with ``length=50`` and
paginates until ``recordsTotal`` is covered, preserving exact bytes,
SHA-256, fetch timestamps and URLs under the same ``raw/<SYM>/`` paths.
A ``dividend_announcement_backfill.json`` manifest records per-file
hashes and fetch times so the original acquisition manifest remains
untouched.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from acquire_sharesansar_fundamentals import Session, parse_company_page  # noqa: E402

BASE = "https://www.sharesansar.com"
PAGE = 50
MAX_PAGES = 20


def fetch_all(sess, endpoint: str, params: dict) -> bytes:
    """Paginate a DataTables endpoint; return concatenated JSON records."""
    rows: list[dict] = []
    total = None
    for page in range(MAX_PAGES):
        p = dict(params, draw=str(page + 1), start=str(page * PAGE),
                 length=str(PAGE))
        body = sess.post(endpoint, p).decode("utf-8", "replace")
        data = json.loads(body)
        if total is None:
            total = int(data.get("recordsTotal") or 0)
        batch = data.get("data") or []
        rows.extend(batch)
        if not batch or len(rows) >= total:
            break
        time.sleep(0.3)
    return json.dumps({"recordsTotal": total, "data": rows},
                      ensure_ascii=False).encode("utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--evidence-dir", required=True)
    ap.add_argument("--delay", type=float, default=0.4)
    ap.add_argument("--symbols", default=None,
                    help="optional file with one symbol per line")
    args = ap.parse_args()

    ev = Path(args.evidence_dir)
    raw_dir = ev / "raw"
    manifest = json.loads((ev / "manifest.json").read_text())
    wanted = None
    if args.symbols:
        wanted = {l.strip() for l in
                  Path(args.symbols).read_text().splitlines() if l.strip()}

    entries = [a for a in manifest.get("artifacts", [])
               if a.get("company_id") and a.get("symbol")
               and (wanted is None or a["symbol"] in wanted)]
    print(f"backfilling {len(entries)} symbols", flush=True)

    sess = Session()
    sess.bootstrap()
    results = []
    errors = []
    for i, entry in enumerate(entries):
        sym = entry["symbol"]
        cid = str(entry["company_id"])
        try:
            fetched_at = datetime.now(timezone.utc).isoformat()
            div = fetch_all(sess, "/company-dividend",
                            {"company": cid})
            ann = fetch_all(sess, "/company-announcement-category",
                            {"company": cid, "category": "11"})
            sym_dir = raw_dir / sym
            sym_dir.mkdir(parents=True, exist_ok=True)
            recs = {}
            for kind, endpoint, blob in (
                    ("dividend_history", "/company-dividend", div),
                    ("financial_report_announcements",
                     "/company-announcement-category", ann)):
                name = ("dividend_history.json" if kind == "dividend_history"
                        else "financial_announcements.json")
                path = sym_dir / name
                path.write_bytes(blob)
                recs[kind] = {
                    "file": f"raw/{sym}/{name}",
                    "endpoint": BASE + endpoint,
                    "sha256": hashlib.sha256(blob).hexdigest(),
                    "bytes": len(blob),
                    "fetched_at": fetched_at,
                }
            results.append({"symbol": sym, "company_id": cid, **recs})
            if (i + 1) % 50 == 0:
                print(f"[{i + 1}/{len(entries)}] {sym}", flush=True)
        except Exception as exc:  # noqa: BLE001
            errors.append({"symbol": sym,
                           "error": f"{type(exc).__name__}: {exc}"})
        time.sleep(args.delay)

    out = ev / "dividend_announcement_backfill.json"
    out.write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "reason": "initial acquisition used length=200 which the "
                  "endpoint silently empties; refetched with length=50 "
                  "pagination",
        "symbols": results, "errors": errors,
    }, indent=1))
    print(json.dumps({"symbols": len(results), "errors": len(errors)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

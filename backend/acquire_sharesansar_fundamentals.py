#!/usr/bin/env python3
"""Acquire listed-company financial disclosures from ShareSansar.

Research-only acquisition. For each ordinary-equity symbol this preserves
the ORIGINAL response bytes of:

  * the company profile page (identity + sector + page provenance),
  * the quarterly financial-statements report (balance sheet, P&L,
    key metrics for the latest reported quarter),
  * the dividend history table,
  * the financial-report announcement listing (publication metadata).

Every artifact is hashed (SHA-256 over the exact response bytes),
timestamped and recorded in a manifest. Nothing is promoted to
canonical/admitted status: artifacts are third-party republished
financial data and remain research evidence only. Resume-safe: symbols
already present in the manifest are skipped unless --force is given.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import ssl
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any

BASE = "https://www.sharesansar.com"
UA = "nepse-research-acquisition/1.0 (contact: local-research)"
CSRF_RE = re.compile(r'name="_token"[^>]*content="([^"]+)"')
ID_RE = re.compile(r'id="companyid"[^>]*>\s*([^<]+?)\s*<')
SYM_RE = re.compile(r'id="symbol"[^>]*>\s*([^<]+?)\s*<')
SEC_RE = re.compile(r'id="sector"[^>]*>\s*([^<]+?)\s*<')
QUARTER_RE = re.compile(r"(\d+(?:st|nd|rd|th)? Quarter \d{4}/\d{4})")


class Session:
    def __init__(self, timeout: float = 30.0) -> None:
        self.timeout = timeout
        self.jar = CookieJar()
        try:
            import certifi
            ctx = ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            ctx = ssl.create_default_context()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar),
            urllib.request.HTTPSHandler(context=ctx))
        self.csrf = ""

    def _open(self, req: urllib.request.Request) -> bytes:
        req.add_header("User-Agent", UA)
        last: Exception | None = None
        for attempt in range(4):
            try:
                with self.opener.open(req, timeout=self.timeout) as resp:
                    return resp.read()
            except urllib.error.URLError as exc:
                last = exc
                time.sleep(2.0 * (attempt + 1))
        raise last if last else RuntimeError("request_failed")

    def get(self, path: str) -> bytes:
        return self._open(urllib.request.Request(BASE + path))

    def post(self, path: str, fields: dict[str, str]) -> bytes:
        body = urllib.parse.urlencode(fields).encode()
        req = urllib.request.Request(BASE + path, data=body, method="POST")
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
        req.add_header("X-Requested-With", "XMLHttpRequest")
        req.add_header("X-CSRF-Token", self.csrf)
        req.add_header("Referer", BASE + "/")
        return self._open(req)

    def bootstrap(self) -> None:
        html = self.get("/").decode("utf-8", "replace")
        m = CSRF_RE.search(html)
        if not m:
            raise RuntimeError("csrf token not found on homepage")
        self.csrf = m.group(1)


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def save_raw(raw_dir: Path, rel: str, data: bytes) -> dict[str, Any]:
    dest = raw_dir / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        dest.write_bytes(data)
    return {
        "path": str(dest.relative_to(raw_dir.parent)),
        "sha256": sha256(data),
        "bytes": len(data),
    }


def parse_company_page(html: str) -> dict[str, str | None]:
    def grab(rx: re.Pattern[str]) -> str | None:
        m = rx.search(html)
        return m.group(1).strip() if m else None
    return {
        "company_id": grab(ID_RE),
        "symbol": grab(SYM_RE),
        "sector": grab(SEC_RE),
    }


def load_universe(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text())
    if isinstance(data, dict) and "cmpjson" in data:
        data = data["cmpjson"]
    return data


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--universe", required=True,
                    help="JSON list of {id,symbol,companyname} (cmpjson)")
    ap.add_argument("--symbols", required=True,
                    help="file with one symbol per line to acquire")
    ap.add_argument("--out", required=True, help="output evidence dir")
    ap.add_argument("--delay", type=float, default=0.35)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    universe = {str(x["symbol"]): x for x in load_universe(Path(args.universe))}
    wanted = [s.strip() for s in Path(args.symbols).read_text().splitlines()
              if s.strip()]
    out = Path(args.out)
    raw_dir = out / "raw"
    manifest_path = out / "manifest.json"
    manifest: dict[str, Any] = {"artifacts": [], "errors": []}
    if manifest_path.exists() and not args.force:
        manifest = json.loads(manifest_path.read_text())
    done_symbols = {a.get("symbol") for a in manifest["artifacts"]
                    if any(k.get("kind") == "company_page"
                           for k in a.get("artifacts", []))}

    sess = Session()
    sess.bootstrap()

    acquired = 0
    for sym in wanted:
        if sym in done_symbols and not args.force:
            continue
        meta = universe.get(sym)
        if meta is None:
            manifest["errors"].append({"symbol": sym, "error": "not_in_universe"})
            continue
        slug = sym.lower()
        fetched_at = datetime.now(timezone.utc).isoformat()
        try:
            page = sess.get(f"/company/{slug}")
            html = page.decode("utf-8", "replace")
            prof = parse_company_page(html)
            if not prof.get("sector"):
                raise RuntimeError("sector_not_found_on_company_page")
            company_id = prof["company_id"] or str(meta["id"])
            sector = str(prof["sector"])
            arts = []
            arts.append({"kind": "company_page",
                         "symbol": sym, **save_raw(
                             raw_dir, f"{sym}/company_page.html", page)})
            q = sess.post("/company-quarterly-report",
                          {"company": company_id, "symbol": sym,
                           "sector": sector})
            arts.append({"kind": "quarterly_report",
                         "symbol": sym, **save_raw(
                             raw_dir, f"{sym}/quarterly_report.html", q)})
            qtext = q.decode("utf-8", "replace")
            quarters = sorted(set(QUARTER_RE.findall(qtext)))
            div = sess.post("/company-dividend",
                            {"company": company_id, "draw": "1", "start": "0",
                             "length": "200"})
            arts.append({"kind": "dividend_history",
                         "symbol": sym, **save_raw(
                             raw_dir, f"{sym}/dividend_history.json", div)})
            ann = sess.post("/company-announcement-category",
                            {"company": company_id, "category": "11",
                             "draw": "1", "start": "0", "length": "200"})
            arts.append({"kind": "financial_report_announcements",
                         "symbol": sym, **save_raw(
                             raw_dir, f"{sym}/financial_announcements.json",
                             ann)})
            manifest["artifacts"].append({
                "symbol": sym, "company_id": company_id, "sector": sector,
                "company_name": meta.get("companyname"),
                "quarters_reported": quarters,
                "fetched_at": fetched_at,
                "source": BASE, "source_class": "third_party_republisher",
                "admitted": False, "artifacts": arts,
            })
            acquired += 1
            if acquired % 25 == 0:
                manifest_path.write_text(json.dumps(manifest, indent=1))
                print(f"[{acquired}] {sym} sector={sector}", flush=True)
        except Exception as exc:  # noqa: BLE001 - record and continue
            manifest["errors"].append({
                "symbol": sym, "error": f"{type(exc).__name__}: {exc}",
                "fetched_at": fetched_at})
            print(f"ERR {sym}: {exc}", flush=True)
        time.sleep(args.delay)
        if args.limit and acquired >= args.limit:
            break

    manifest_path.write_text(json.dumps(manifest, indent=1))
    print(f"done: {acquired} symbols, {len(manifest['errors'])} errors -> "
          f"{manifest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Enrich existing pinned audit using exact source bytes; never promote data."""
import argparse
import csv
import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen
from audit_issue20_listing_archive import PINS, rows

def boundaries(payload, expected_sha):
    if hashlib.sha256(payload).hexdigest() != expected_sha:
        raise ValueError("source SHA-256 mismatch")
    reader = csv.DictReader(io.StringIO(payload.decode("utf-8-sig")), strict=True)
    raw, valid, positive = [], [], []
    for row in reader:
        r = {k.strip().lower(): v for k,v in row.items() if k}
        try:
            d = date.fromisoformat(r["date"].strip())
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
        raw.append(d)
        try:
            o,h,l,c,v = [Decimal(r[k].strip()) for k in ("open","high","low","close","volume")]
            if not all(x.is_finite() for x in (o,h,l,c,v)):
                continue
            if v < 0 or v != v.to_integral_value() or min(o,h,l,c) <= 0 or h < max(o,l,c) or l > min(o,h,c):
                continue
        except (ArithmeticError, KeyError, AttributeError, ValueError):
            continue
        valid.append(d)
        if min(o,h,l,c) > 0 and v > 0:
            positive.append(d)
    return {"first_raw_date": min(raw).isoformat() if raw else None,
            "first_date": min(valid).isoformat() if valid else None,
            "first_positive_volume_date": min(positive).isoformat() if positive else None}

def enrich(audit, symbols):
    jobs = []
    for repo,pin in PINS.items():
        source = audit["repositories"][repo]
        if source["commit_sha"] != pin or source["download_errors"]:
            raise ValueError("unpinned or incomplete source")
        for f in source["files"]:
            if f["symbol"] in symbols:
                jobs.append((repo,pin,f))
    if len(jobs) != len(symbols)*len(PINS) or len({(r,f["symbol"]) for r,p,f in jobs}) != len(jobs):
        raise ValueError("missing or duplicate target archive")
    def process(job):
        repo,pin,f = job
        url = "https://raw.githubusercontent.com/" + repo + "/" + pin + "/" + quote(f["path"],safe="/")
        with urlopen(url, timeout=60) as response:
            payload = response.read()
        b = boundaries(payload,f["sha256"])
        if b["first_date"] != f["first_date"]:
            raise ValueError("prior valid boundary mismatch: " + f["symbol"])
        f.update(b)
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(process,jobs))
    return audit

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("audit","candidates","output"):
        p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args()
    audit=json.loads(a.audit.read_text())
    audit["boundary_parent_sha256"]=hashlib.sha256(a.audit.read_bytes()).hexdigest()
    enriched=enrich(audit,{r["symbol"] for r in rows(a.candidates)})
    a.output.write_text(json.dumps(enriched,sort_keys=True)+"\n")
if __name__ == "__main__":
    main()

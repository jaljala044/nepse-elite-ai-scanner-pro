#!/usr/bin/env python3
"""Capture NEPSE's official company list (sector classification) as raw evidence.

GET /api/nots/company/list returns ~650 company records including sectorName —
the only official sector-membership field discovered across the probed NEPSE
endpoints (security/classification has no sector field).

Raw response bytes are preserved before parsing. Authentication tokens are
never written to disk. Requires the `nepse_client` package for its token flow.
"""
import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from capture_immutable import ensure_new_paths, write_new_bytes, write_new_text
from urllib.parse import urlparse

ENDPOINT_PATH = "/api/nots/company/list"
SOURCE_URL = "https://nepalstock.com.np" + ENDPOINT_PATH
OFFICIAL_HOSTS = {"nepalstock.com.np", "www.nepalstock.com.np", "newweb.nepalstock.com"}


def capture(output_dir: Path) -> dict:
    from nepse_client import NepseClient

    output_dir.mkdir(parents=True, exist_ok=True)
    raw_name = "nepse_official_company_list_2026-11-29.raw.json"
    ensure_new_paths([output_dir / raw_name, output_dir / "company_list_capture_report.json", output_dir / "SHA256SUMS"])
    client = NepseClient(timeout=60.0)
    captured = {}

    def save_response(response):
        parsed = urlparse(str(response.url))
        if parsed.path.rstrip("/") != ENDPOINT_PATH:
            return
        response.read()
        captured["item"] = {
            "url": str(response.url),
            "status": response.status_code,
            "headers": {
                key: response.headers.get(key)
                for key in ("date", "content-type", "content-length", "server")
                if response.headers.get(key) is not None
            },
            "body": response.content,
            "origin_verified": (
                parsed.scheme == "https"
                and parsed.hostname in OFFICIAL_HOSTS
                and parsed.port in (None, 443)
            ),
        }

    client.client.event_hooks["response"].append(save_response)
    request_error = None
    try:
        client.requestGETAPI(url=ENDPOINT_PATH)
    except Exception as exc:
        request_error = {"type": type(exc).__name__, "message": str(exc)[:300]}
    finally:
        client.close()

    item = captured.get("item")
    if item is None:
        raise RuntimeError(f"no response captured for {ENDPOINT_PATH}: {request_error}")

    body = item["body"]
    sha = hashlib.sha256(body).hexdigest()
    write_new_bytes(output_dir / raw_name, body)

    records = None
    try:
        records = json.loads(body)
    except Exception:
        pass
    sector_counts = Counter()
    with_sector = 0
    if isinstance(records, list):
        for row in records:
            if isinstance(row, dict):
                sector = row.get("sectorName")
                if sector:
                    with_sector += 1
                    sector_counts[sector] += 1

    report = {
        "source_id": "NEPSE_OFFICIAL_COMPANY_LIST",
        "endpoint_path": ENDPOINT_PATH,
        "source_url": SOURCE_URL,
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "request_url": item["url"],
        "http_status": item["status"],
        "response_headers": item["headers"],
        "response_bytes": len(body),
        "response_sha256": sha,
        "origin_verified": item["origin_verified"],
        "record_count": len(records) if isinstance(records, list) else None,
        "records_with_sector_name": with_sector,
        "sector_counts": dict(sorted(sector_counts.items())),
        "request_error": request_error,
        "raw_file": raw_name,
        "promotion_allowed": False,
        "policy": "raw primary-source capture only; sector assignments require dated membership evidence before promotion",
    }
    write_new_text(output_dir / "company_list_capture_report.json", 
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    write_new_text(output_dir / "SHA256SUMS", f"{sha}  {raw_name}\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    report = capture(args.output_dir)
    print(json.dumps({k: report[k] for k in (
        "source_id", "retrieved_at_utc", "http_status", "response_bytes",
        "response_sha256", "record_count", "records_with_sector_name", "origin_verified")}, indent=2))
    print("sectors:", len(report["sector_counts"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

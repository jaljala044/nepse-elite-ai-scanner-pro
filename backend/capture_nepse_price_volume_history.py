#!/usr/bin/env python3
"""Capture NEPSE's official date-parametric price/volume endpoint as raw evidence.

GET/POST /api/nots/nepse-data/today-price?size=500&businessDate=YYYY-MM-DD returns
the full-market price/volume list for a single business date. The endpoint only
retains roughly the last twelve months; dates outside retention return HTTP 500
"Searched Date is not valid" and are recorded as request errors, not closures.

Raw response bytes are preserved per date before parsing; authentication tokens
are never written to disk.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

from capture_immutable import ensure_new_paths, write_new_bytes, write_new_text
from urllib.parse import parse_qs, urlparse

SOURCE_ID = "NEPSE_OFFICIAL_PRICE_VOLUME_HISTORY"
ENDPOINT_PATH = "/api/nots/nepse-data/today-price"
OFFICIAL_HOSTS = {"nepalstock.com.np", "www.nepalstock.com.np", "newweb.nepalstock.com"}


def _date_range(start: date, end: date) -> list[date]:
    days = []
    current = start
    while current <= end:
        days.append(current)
        current += timedelta(days=1)
    return days


def capture(output_dir: Path, start: str, end: str) -> dict:
    from nepse_client import NepseClient

    output_dir.mkdir(parents=True, exist_ok=True)
    days = _date_range(date.fromisoformat(start), date.fromisoformat(end))
    if not days:
        raise ValueError("start date must not be after end date")
    ensure_new_paths([output_dir / (day.isoformat() + "-response-body.bin") for day in days] + [output_dir / "capture-report.json", output_dir / "SHA256SUMS"])
    client = NepseClient(timeout=60.0)
    captured: dict[str, dict] = {}

    def save_response(response) -> None:
        parsed = urlparse(str(response.url))
        if parsed.path.rstrip("/") != ENDPOINT_PATH:
            return
        response.read()
        query = parse_qs(parsed.query)
        business_date = (query.get("businessDate") or [None])[0]
        if not business_date:
            return
        captured[business_date] = {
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
    request_errors: list[dict] = []
    day_reports = []
    try:
        for day in days:
            iso = day.isoformat()
            before = set(captured)
            try:
                client.getPriceVolumeHistory(iso)
            except Exception as exc:
                request_errors.append({
                    "business_date": iso,
                    "type": type(exc).__name__,
                    "message": str(exc)[:200],
                })
            item = captured.get(iso)
            if item is None:
                request_errors.append({"business_date": iso, "type": "NoResponseCaptured"})
                continue
            body = item["body"]
            sha = hashlib.sha256(body).hexdigest() if body else None
            filename = f"{iso}-response-body.bin"
            write_new_bytes(output_dir / filename, body)
            row_count = None
            try:
                payload = json.loads(body)
                content = payload.get("content", []) if isinstance(payload, dict) else payload
                row_count = len(content) if isinstance(content, list) else None
            except Exception:
                pass
            day_reports.append({
                "business_date": iso,
                "request_url": item["url"],
                "http_status": item["status"],
                "response_bytes": len(body),
                "response_sha256": sha,
                "row_count": row_count,
                "origin_verified": item["origin_verified"],
                "filename": filename,
            })
            captured.pop(iso, None)
            _ = before
    finally:
        client.close()

    report = {
        "source_id": SOURCE_ID,
        "endpoint_path": ENDPOINT_PATH,
        "window": {"start": start, "end": end},
        "retrieved_at_utc": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc
        ).isoformat().replace("+00:00", "Z"),
        "day_reports": day_reports,
        "days_captured": len(day_reports),
        "request_errors": request_errors,
        "calendar_claims_promoted": False,
        "canonical_promotion_allowed": False,
        "policy": "raw primary-source capture only; review before any calendar promotion",
    }
    write_new_text(output_dir / "capture-report.json", 
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    write_new_text(output_dir / "SHA256SUMS", 
        "".join(f"{d['response_sha256']}  {d['filename']}\n"
                for d in day_reports if d["response_sha256"]),
        encoding="utf-8",
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--start", required=True, help="YYYY-MM-DD")
    parser.add_argument("--end", required=True, help="YYYY-MM-DD")
    args = parser.parse_args()
    report = capture(args.output_dir, args.start, args.end)
    print(json.dumps({k: report[k] for k in (
        "source_id", "retrieved_at_utc", "days_captured", "window")}, indent=2))
    print("request_errors:", len(report["request_errors"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

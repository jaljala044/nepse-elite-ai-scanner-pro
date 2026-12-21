#!/usr/bin/env python3
"""Capture NEPSE's official security-classification API as immutable raw evidence.

A capture is complete only when every reported page is present exactly once,
all responses are successful and parseable, and row IDs/symbols are unique.
A partial capture is retained for diagnosis but the command exits non-zero.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from capture_immutable import ensure_new_paths, write_new_bytes, write_new_text
from urllib.parse import parse_qs, urlparse

SOURCE_ID = "NEPSE_OFFICIAL_SECURITY_CLASSIFICATION"
ENDPOINT_PATH = "/api/nots/security/classification"
SOURCE_URL = "https://nepalstock.com.np" + ENDPOINT_PATH
PAGE_SIZE = 20
OFFICIAL_HOSTS = {"nepalstock.com.np", "www.nepalstock.com.np", "newweb.nepalstock.com"}


def _capture_integrity_errors(page_reports: list[dict], total_pages: int | None,
                              all_rows: list[dict], request_errors: list[dict]) -> list[str]:
    errors: list[str] = []
    if request_errors:
        errors.append("request_errors_present")
    if not isinstance(total_pages, int) or total_pages < 1:
        errors.append("total_pages_missing_or_invalid")
        return errors
    observed_pages = [item.get("requested_page") for item in page_reports]
    if len(page_reports) != total_pages:
        errors.append(f"page_count:{len(page_reports)}:expected:{total_pages}")
    if sorted(p for p in observed_pages if isinstance(p, int)) != list(range(total_pages)):
        errors.append("page_sequence_incomplete_or_duplicated")
    for item in page_reports:
        page = item.get("requested_page")
        if item.get("http_status") != 200:
            errors.append(f"page_{page}:http_status_not_200")
        if item.get("origin_verified") is not True:
            errors.append(f"page_{page}:official_https_origin_not_verified")
        if not item.get("response_sha256") or item.get("response_bytes", 0) <= 0:
            errors.append(f"page_{page}:response_body_missing")
        if item.get("payload_valid") is not True:
            errors.append(f"page_{page}:payload_invalid")
        if item.get("total_pages_reported") != total_pages:
            errors.append(f"page_{page}:total_pages_inconsistent")
    ids = [str(row.get("id", "")).strip() for row in all_rows]
    symbols = [str(row.get("symbol", "")).strip().upper() for row in all_rows]
    if not all(ids):
        errors.append("security_id_missing")
    if not all(symbols):
        errors.append("symbol_missing")
    if len(ids) != len(set(ids)):
        errors.append("duplicate_security_id")
    if len(symbols) != len(set(symbols)):
        errors.append("duplicate_symbol")
    if not all_rows:
        errors.append("no_security_rows_captured")
    return errors


def capture(output_dir: Path, max_pages: int = 40) -> dict:
    from nepse_client import NepseClient

    if max_pages < 1:
        raise ValueError("max_pages must be at least 1")
    output_dir.mkdir(parents=True, exist_ok=True)
    ensure_new_paths([output_dir / ("page-" + str(index).zfill(3) + "-response-body.bin") for index in range(max_pages)] + [output_dir / "capture-report.json", output_dir / "SHA256SUMS", output_dir / "parsed-classification.json"])
    client = NepseClient(timeout=60.0)
    captured_pages: list[dict] = []

    def save_response(response) -> None:
        parsed = urlparse(str(response.url))
        if parsed.path.rstrip("/") != ENDPOINT_PATH:
            return
        response.read()
        captured_pages.append({
            "url": str(response.url),
            "requested_page": (
                int(parse_qs(parsed.query).get("page", [""])[0])
                if parse_qs(parsed.query).get("page", [""])[0].isdigit() else None
            ),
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
        })

    client.client.event_hooks["response"].append(save_response)
    request_errors: list[dict] = []
    total_pages = None
    try:
        page = 0
        while page < max_pages:
            before = len(captured_pages)
            try:
                payload = client.requestGETAPI(f"{ENDPOINT_PATH}?page={page}")
            except Exception as exc:
                request_errors.append({
                    "page": page,
                    "type": type(exc).__name__,
                    "message": str(exc)[:300],
                })
                break
            if isinstance(payload, dict):
                tp = payload.get("totalPages")
                if isinstance(tp, int):
                    if total_pages is not None and total_pages != tp:
                        request_errors.append({
                            "page": page, "type": "InconsistentTotalPages",
                            "message": f"reported {tp}, previously {total_pages}",
                        })
                    total_pages = tp
            content = payload.get("content", []) if isinstance(payload, dict) else payload
            if not content:
                break
            if len(captured_pages) == before:
                request_errors.append({"page": page, "type": "NoResponseCaptured"})
                break
            page += 1
            if total_pages is not None and page >= total_pages:
                break
        if total_pages is not None and total_pages > max_pages:
            request_errors.append({
                "page": max_pages, "type": "MaxPagesExceeded",
                "message": f"API reports {total_pages} pages; configured limit is {max_pages}",
            })
    finally:
        client.close()

    page_reports = []
    all_rows: list[dict] = []
    for index, item in enumerate(captured_pages):
        body = item["body"]
        sha = hashlib.sha256(body).hexdigest() if body else None
        filename = f"page-{index:03d}-response-body.bin"
        write_new_bytes(output_dir / filename, body)
        parsed_payload = None
        try:
            parsed_payload = json.loads(body)
        except Exception:
            pass
        rows = []
        reported_pages = None
        if isinstance(parsed_payload, dict):
            candidate = parsed_payload.get("content")
            if isinstance(candidate, list):
                rows = candidate
            reported_pages = parsed_payload.get("totalPages")
        elif isinstance(parsed_payload, list):
            rows = parsed_payload
        payload_valid = (
            item["status"] == 200
            and isinstance(parsed_payload, dict)
            and isinstance(parsed_payload.get("content"), list)
            and isinstance(reported_pages, int)
        )
        all_rows.extend(row for row in rows if isinstance(row, dict))
        page_reports.append({
            "page_index": index,
            "requested_page": item["requested_page"],
            "request_url": item["url"],
            "http_status": item["status"],
            "response_bytes": len(body),
            "response_sha256": sha,
            "response_headers": item["headers"],
            "origin_verified": item["origin_verified"],
            "payload_valid": payload_valid,
            "total_pages_reported": reported_pages,
            "row_count": len(rows),
            "filename": filename,
        })

    symbols = [row.get("symbol") for row in all_rows]
    ids = [row.get("id") for row in all_rows]
    integrity_errors = _capture_integrity_errors(
        page_reports, total_pages, all_rows, request_errors
    )
    report = {
        "source_id": SOURCE_ID,
        "endpoint_path": ENDPOINT_PATH,
        "source_url": SOURCE_URL,
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "page_reports": page_reports,
        "pages_captured": len(page_reports),
        "total_pages_reported": total_pages,
        "row_count": len(all_rows),
        "unique_symbol_count": len({s for s in symbols if s}),
        "duplicate_symbol_count": len(symbols) - len({s for s in symbols if s}),
        "unique_security_id_count": len({str(value) for value in ids if value not in (None, "")}),
        "duplicate_security_id_count": len(ids) - len({str(value) for value in ids if value not in (None, "")}),
        "fields_of_interest": ["id", "symbol", "listingDate", "tradingStartDate",
                               "activeStatus", "isin", "instrumentType"],
        "request_errors": request_errors,
        "integrity_errors": integrity_errors,
        "capture_complete": not integrity_errors,
        "calendar_claims_promoted": False,
        "canonical_promotion_allowed": False,
        "policy": "raw primary-source capture only; incomplete captures are diagnostic and cannot support lifecycle promotion",
    }
    write_new_text(output_dir / "capture-report.json", 
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    write_new_text(output_dir / "SHA256SUMS", 
        "".join(f"{p['response_sha256']}  {p['filename']}\n"
                for p in page_reports if p["response_sha256"]),
        encoding="utf-8",
    )
    write_new_text(output_dir / "parsed-classification.json", 
        json.dumps(all_rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--max-pages", type=int, default=40)
    args = parser.parse_args()
    report = capture(args.output_dir, args.max_pages)
    print(json.dumps({k: report[k] for k in (
        "source_id", "retrieved_at_utc", "pages_captured", "total_pages_reported",
        "row_count", "unique_symbol_count", "duplicate_symbol_count",
        "capture_complete", "integrity_errors", "request_errors")}, indent=2))
    return 0 if report["capture_complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

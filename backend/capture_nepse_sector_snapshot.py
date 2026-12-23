"""Capture the public NEPSE security-detail sector field as a current snapshot.

The endpoint is observed in the public company-detail page network traffic:
GET https://www.nepalstock.com.np/api/nots/security/{security_id}

A current `companyId.sectorMaster.sectorDescription` is not an effective
membership date. This adapter never invents effective_from/effective_to and
never marks membership verified or admissible.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

OFFICIAL_HOST = "www.nepalstock.com.np"
_ENDPOINT_PREFIX = "/api/nots/security/"
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_USER_AGENT = "NEPSE-ELITE-AI-SCANNER/0.2 (read-only public sector evidence capture)"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _certificate_sha256(response: httpx.Response) -> str:
    try:
        stream = response.extensions["network_stream"]
        ssl_object = stream.get_extra_info("ssl_object")
        certificate = ssl_object.getpeercert(binary_form=True)
    except (KeyError, AttributeError, TypeError):
        certificate = None
    if not certificate:
        raise ValueError("verified_tls_peer_certificate_unavailable")
    return hashlib.sha256(certificate).hexdigest()


def _strict_json(raw: bytes) -> Any:
    def pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate_json_key")
            result[key] = value
        return result

    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError("non_finite_json_number")))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("nepse_security_response_invalid_json") from exc


def parse_security_sector(payload: Any, requested_security_id: str) -> dict[str, Any]:
    """Extract only identity/type/sector fields; no effective dates are inferred."""
    if not isinstance(payload, dict) or not isinstance(payload.get("security"), dict):
        raise ValueError("nepse_security_response_missing_security_object")
    security = payload["security"]
    returned_id = security.get("id")
    if str(returned_id) != requested_security_id:
        raise ValueError("nepse_security_id_mismatch")
    instrument = security.get("instrumentType")
    instrument_code = instrument.get("code") if isinstance(instrument, dict) else None
    if instrument_code != "EQ":
        raise ValueError("nepse_security_is_not_ordinary_equity")
    symbol = security.get("symbol")
    name = security.get("securityName")
    company = security.get("companyId")
    sector_master = company.get("sectorMaster") if isinstance(company, dict) else None
    sector = sector_master.get("sectorDescription") if isinstance(sector_master, dict) else None
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("nepse_security_symbol_missing")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("nepse_security_name_missing")
    if not isinstance(sector, str) or not sector.strip():
        sector = None
    return {
        "security_id": requested_security_id,
        "symbol": symbol.strip().upper(),
        "security_name": name.strip(),
        "instrument_type": instrument_code,
        "sector_label": sector.strip() if sector else None,
        "sector_status": "current_snapshot_observed" if sector else "unknown_missing_sector",
        "effective_from": None,
        "effective_to": None,
        "effective_date_status": "not_provided_by_endpoint",
    }


def _safe_security_id(value: Any) -> str:
    text = str(value).strip()
    if not re.fullmatch(r"[1-9][0-9]{0,9}", text):
        raise ValueError("security_id_must_be_positive_decimal")
    return text


def _persist_immutable(root: Path, source_id: str, raw: bytes, metadata: dict[str, Any]) -> tuple[str, str]:
    digest = hashlib.sha256(raw).hexdigest()
    raw_path = root / f"{source_id}-{digest}.json"
    encoded = json.dumps(metadata, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    metadata_digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    metadata_path = root / f"{source_id}-{digest}-{metadata_digest}.capture.json"
    root.mkdir(parents=True, exist_ok=True)
    if raw_path.exists():
        if raw_path.read_bytes() != raw:
            raise RuntimeError("content_addressed_response_path_conflict")
    else:
        raw_path.write_bytes(raw)
    encoded = json.dumps(metadata, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    if metadata_path.exists():
        if metadata_path.read_text(encoding="utf-8") != encoded:
            raise RuntimeError("content_addressed_metadata_path_conflict")
    else:
        metadata_path.write_text(encoded, encoding="utf-8")
    return str(raw_path), str(metadata_path)



def parse_security_directory(payload: Any) -> dict[str, dict[str, str | None]]:
    """Validate the public non-delisted directory without assuming all rows are equities."""
    if not isinstance(payload, list):
        raise ValueError("nepse_security_directory_must_be_array")
    result: dict[str, dict[str, str | None]] = {}
    seen_symbols: set[str] = set()
    for index, row in enumerate(payload):
        if not isinstance(row, dict):
            raise ValueError(f"nepse_security_directory_row_{index}_invalid")
        security_id = _safe_security_id(row.get("id"))
        symbol = row.get("symbol")
        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError(f"nepse_security_directory_row_{index}_symbol_missing")
        symbol = symbol.strip().upper()
        if security_id in result or symbol in seen_symbols:
            raise ValueError("nepse_security_directory_duplicate_identity")
        active_status = row.get("activeStatus")
        result[security_id] = {"symbol": symbol, "active_status": str(active_status) if active_status is not None else None}
        seen_symbols.add(symbol)
    if not result:
        raise ValueError("nepse_security_directory_empty")
    return result


def capture_security_directory(client: httpx.Client, *, output_dir: str | Path) -> dict[str, Any]:
    """Capture the public NEPSE non-delisted security directory and return its identity map."""
    url = f"https://{OFFICIAL_HOST}/api/nots/security?nonDelisted=true"
    response = client.get(url, headers={"Accept": "application/json", "User-Agent": _USER_AGENT})
    if response.status_code != 200:
        raise ValueError(f"nepse_directory_http_status_not_200:{response.status_code}")
    if response.url.host != OFFICIAL_HOST or response.url.scheme != "https" or response.url.path != "/api/nots/security":
        raise ValueError("nepse_directory_response_origin_changed")
    if response.url.query != b"nonDelisted=true":
        raise ValueError("nepse_directory_query_changed")
    if response.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise ValueError("nepse_directory_content_type_not_json")
    raw = response.content
    if not raw or len(raw) > 10 * 1024 * 1024:
        raise ValueError("nepse_directory_response_size_out_of_bounds")
    tls_fingerprint = _certificate_sha256(response)
    payload = _strict_json(raw)
    directory = parse_security_directory(payload)
    captured = _utc_now()
    metadata = {
        "source_id": "nepse-public-security-directory",
        "publisher": "Nepal Stock Exchange",
        "capture_method": "direct_https_verified_transport",
        "request_method": "GET",
        "request_url": url,
        "response_url": str(response.url),
        "retrieved_at_utc": captured,
        "http_status": response.status_code,
        "content_type": response.headers.get("content-type"),
        "raw_byte_count": len(raw),
        "raw_payload_sha256": hashlib.sha256(raw).hexdigest(),
        "tls_peer_certificate_sha256": tls_fingerprint,
        "tls_verification": "httpx_default_verified_tls",
        "hostname_verification": "httpx_verified_hostname",
        "directory_entry_count": len(directory),
        "scope": "current_non_delisted_security_directory",
        "completeness_status": "exchange_endpoint_returned_full_payload; universe_scope_requires_review",
    }
    raw_path, metadata_path = _persist_immutable(Path(output_dir), "nepse-security-directory", raw, metadata)
    return {
        "entries": directory,
        "metadata": metadata,
        "raw_payload_path": raw_path,
        "metadata_path": metadata_path,
    }


def capture_security(
    client: httpx.Client,
    security_id: str,
    *,
    output_dir: str | Path,
    captured_at: str | None = None,
) -> dict[str, Any]:
    security_id = _safe_security_id(security_id)
    url = f"https://{OFFICIAL_HOST}{_ENDPOINT_PREFIX}{security_id}"
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != OFFICIAL_HOST or parsed.path != f"{_ENDPOINT_PREFIX}{security_id}":
        raise ValueError("request_url_outside_official_nepse_security_endpoint")
    response = client.get(url, headers={"Accept": "application/json", "User-Agent": _USER_AGENT})
    if response.status_code != 200:
        raise ValueError(f"nepse_http_status_not_200:{response.status_code}")
    if response.url.host != OFFICIAL_HOST or response.url.scheme != "https":
        raise ValueError("nepse_response_origin_changed")
    if response.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise ValueError("nepse_response_content_type_not_json")
    raw = response.content
    if not raw or len(raw) > _MAX_RESPONSE_BYTES:
        raise ValueError("nepse_response_size_out_of_bounds")
    tls_fingerprint = _certificate_sha256(response)
    payload = _strict_json(raw)
    record = parse_security_sector(payload, security_id)
    captured = captured_at or _utc_now()
    metadata = {
        "source_id": "nepse-public-security-detail",
        "publisher": "Nepal Stock Exchange",
        "capture_method": "direct_https_verified_transport",
        "request_method": "GET",
        "request_url": url,
        "response_url": str(response.url),
        "retrieved_at_utc": captured,
        "http_status": response.status_code,
        "content_type": response.headers.get("content-type"),
        "raw_byte_count": len(raw),
        "raw_payload_sha256": hashlib.sha256(raw).hexdigest(),
        "tls_peer_certificate_sha256": tls_fingerprint,
        "tls_verification": "httpx_default_verified_tls",
        "hostname_verification": "httpx_verified_hostname",
        "record": record,
        "scope": "current_snapshot_only",
        "effective_date_status": "not_provided_by_endpoint",
        "historical_membership_verified": False,
        "membership_admission_allowed": False,
        "production_sector_signals_allowed": False,
    }
    raw_path, metadata_path = _persist_immutable(Path(output_dir), "nepse-security", raw, metadata)
    metadata["raw_payload_path"] = raw_path
    metadata["metadata_path"] = metadata_path
    return metadata


def load_equity_ids(path: str | Path) -> list[dict[str, str]]:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    required = {"symbol", "security_id", "instrument_type"}
    if not rows or not required.issubset(rows[0]):
        raise ValueError("input_csv_requires_symbol_security_id_instrument_type")
    selected = []
    seen_ids: set[str] = set()
    seen_symbols: set[str] = set()
    for row in rows:
        if row.get("instrument_type", "").strip().upper() != "EQUITY":
            continue
        symbol = row.get("symbol", "").strip().upper()
        security_id = _safe_security_id(row.get("security_id", ""))
        if not symbol:
            raise ValueError("input_symbol_missing")
        if security_id in seen_ids or symbol in seen_symbols:
            raise ValueError("input_equity_identity_duplicate")
        seen_ids.add(security_id)
        seen_symbols.add(symbol)
        selected.append({"symbol": symbol, "security_id": security_id})
    if not selected:
        raise ValueError("input_contains_no_equities")
    return selected


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--equity-csv", required=True, type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("data/evidence/raw/nepse/sector-snapshot"))
    parser.add_argument("--timeout-seconds", type=float, default=20.0)
    args = parser.parse_args()
    if not 1 <= args.timeout_seconds <= 120:
        parser.error("--timeout-seconds must be between 1 and 120")
    equities = load_equity_ids(args.equity_csv)
    results = []
    failures = []
    # Sequential requests intentionally limit load on the public exchange site.
    directory_metadata = None
    with httpx.Client(timeout=args.timeout_seconds, follow_redirects=False, verify=True) as client:
        try:
            directory_capture = capture_security_directory(client, output_dir=args.output_dir)
            directory = directory_capture["entries"]
            directory_metadata = {
                **directory_capture["metadata"],
                "raw_payload_path": directory_capture["raw_payload_path"],
                "metadata_path": directory_capture["metadata_path"],
            }
        except (httpx.HTTPError, ValueError, RuntimeError) as exc:
            print(json.dumps({"status": "blocked", "reason": f"official_security_directory_capture_failed:{exc}"}, indent=2))
            return 2
        for item in equities:
            official = directory.get(item["security_id"])
            if official is None or official["symbol"] != item["symbol"]:
                failures.append({
                    "security_id": item["security_id"], "symbol": item["symbol"],
                    "reason": "official_security_directory_missing_or_symbol_mismatch",
                    "official_directory_symbol": official["symbol"] if official else None,
                })
                continue
            try:
                result = capture_security(client, item["security_id"], output_dir=args.output_dir)
                result["expected_symbol"] = item["symbol"]
                result["symbol_match"] = result["record"]["symbol"] == item["symbol"]
                result["directory_active_status"] = official["active_status"]
                results.append(result)
            except (httpx.HTTPError, ValueError, RuntimeError) as exc:
                reason = str(exc)
                failures.append({"security_id": item["security_id"], "symbol": item["symbol"], "reason": reason})
                # Do not issue 280 more requests after the source rejects access.
                if "http_status_not_200:401" in reason or "http_status_not_200:403" in reason:
                    break
    summary = {
        "source_id": "nepse-public-security-detail",
        "captured_at_utc": _utc_now(),
        "input_equity_count": len(equities),
        "official_directory_entry_count": directory_metadata.get("directory_entry_count", 0) if directory_metadata else 0,
        "official_directory_raw_sha256": directory_metadata.get("raw_payload_sha256") if directory_metadata else None,
        "captured_count": len(results),
        "sector_observed_count": sum(row["record"]["sector_label"] is not None for row in results),
        "symbol_mismatch_count": sum(not row["symbol_match"] for row in results),
        "failures": failures,
        "records": results,
        "scope": "current_snapshot_only",
        "effective_date_status": "not_provided_by_endpoint",
        "complete": len(results) == len(equities) and not failures,
        "historical_membership_verified": False,
        "membership_admission_allowed": False,
        "production_sector_signals_allowed": False,
    }
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(summary, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    summary_digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    summary_path = output / f"capture-summary-{summary_digest}.json"
    if summary_path.exists() and summary_path.read_text(encoding="utf-8") != encoded:
        raise RuntimeError("content_addressed_summary_path_conflict")
    if not summary_path.exists():
        summary_path.write_text(encoded, encoding="utf-8")
    print(json.dumps({"summary_path": str(summary_path), **{k: v for k, v in summary.items() if k != "records"}}, indent=2))
    return 0 if summary["complete"] and summary["symbol_mismatch_count"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())

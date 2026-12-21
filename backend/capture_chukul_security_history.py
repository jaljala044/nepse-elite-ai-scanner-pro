#!/usr/bin/env python3
"""Capture Chukul NEPSE daily history (unadjusted OHLCV) as immutable raw evidence.

Chukul is a secondary aggregator (provider tier ``secondary_collection`` in
``app/historical_market_data_policy.py``). Its ``historydata`` endpoint returns
TradingView-style columnar JSON ``{t, o, h, l, c, vol, amt}`` covering each
symbol's available history; the earliest bar is used here as an independent
first-observed-trade cross-check against NEPSE official lifecycle dates.

Raw response bytes are preserved per symbol before parsing; no credentials are
used or stored.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from capture_immutable import ensure_new_paths, write_new_bytes, write_new_text
from urllib.parse import quote

SOURCE_ID = "CHUKUL_HISTORYDATA_UNADJUSTED"
ENDPOINT_PATH = "/api/data/historydata/data/"
SOURCE_URL = "https://chukul.com" + ENDPOINT_PATH
OFFICIAL_HOSTS = {"chukul.com", "www.chukul.com"}
REQUEST_DELAY_SECONDS = 0.35


def _symbol_list(classification_path: Path) -> list[str]:
    rows = json.loads(classification_path.read_text(encoding="utf-8"))
    symbols = sorted({row.get("symbol") for row in rows if row.get("symbol")})
    return symbols


def _first_last_bar(payload: object) -> tuple[str | None, str | None, int]:
    if not isinstance(payload, dict):
        return None, None, 0
    times = payload.get("t")
    volumes = payload.get("vol")
    if (not isinstance(times, list) or not times
            or not isinstance(volumes, list) or len(volumes) != len(times)):
        return None, None, 0
    # Lifecycle first-trade evidence must use the first positive-volume bar,
    # not merely the earliest timestamp (which may be a zero-volume placeholder).
    # Chukul timestamps are epoch seconds at ~18:15 UTC, i.e. NPT midnight of
    # the following calendar day; convert to NPT (UTC+5:45) before taking date.
    import math
    from datetime import timedelta
    npt = timezone(timedelta(hours=5, minutes=45))
    dates = []
    for ts, volume in zip(times, volumes):
        if (not isinstance(ts, (int, float)) or isinstance(ts, bool)
                or not math.isfinite(ts)
                or not isinstance(volume, (int, float)) or isinstance(volume, bool)
                or not math.isfinite(volume) or volume <= 0):
            continue
        try:
            dates.append(datetime.fromtimestamp(ts, tz=npt).date().isoformat())
        except (OverflowError, OSError, ValueError):
            continue
    if not dates:
        return None, None, len(times)
    return min(dates), max(dates), len(times)


def _ssl_context():
    import ssl
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def capture(symbols: list[str], output_dir: Path) -> dict:
    import urllib.request
    import urllib.error

    output_dir.mkdir(parents=True, exist_ok=True)
    sym_dir = output_dir / "symbols"
    sym_dir.mkdir(exist_ok=True)
    if len(set(symbols)) != len(symbols) or any(not s or s in {'.', '..'} or not s.isascii() or any(not (ch.isalnum() or ch in '._-') for ch in s) for s in symbols):
        raise ValueError('symbols must be unique, path-safe ASCII identifiers')
    ensure_new_paths([output_dir / 'capture-report.json', output_dir / 'SHA256SUMS', output_dir / 'parsed-history-summary.json', *(sym_dir / (s + '.json') for s in symbols)])
    page_reports: list[dict] = []
    request_errors: list[dict] = []
    ssl_context = _ssl_context()

    import time as _time
    now_ts = int(_time.time())
    for index, symbol in enumerate(symbols):
        url = (f"{SOURCE_URL}?symbol={quote(symbol)}"
               f"&from=631152000&to={now_ts}")
        body = b""
        status = None
        headers_out: dict[str, str | None] = {}
        for attempt in range(2):
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
            )
            try:
                with urllib.request.urlopen(req, timeout=60, context=ssl_context) as resp:
                    body = resp.read()
                    status = resp.status
                    headers_out = {
                        key: resp.headers.get(key)
                        for key in ("date", "content-type", "content-length", "server")
                        if resp.headers.get(key) is not None
                    }
                break
            except urllib.error.HTTPError as exc:
                status = exc.code
                body = exc.read() or b""
                if exc.code in (429, 500, 502, 503) and attempt == 0:
                    time.sleep(2.0)
                    continue
                break
            except Exception as exc:
                request_errors.append({
                    "symbol": symbol, "attempt": attempt,
                    "type": type(exc).__name__, "message": str(exc)[:300],
                })
                break
        filename = f"{symbol}.json"
        write_new_bytes(sym_dir / filename, body)
        sha = hashlib.sha256(body).hexdigest() if body else None
        parsed = None
        try:
            parsed = json.loads(body)
        except Exception:
            pass
        first, last, count = _first_last_bar(parsed)
        page_reports.append({
            "symbol": symbol,
            "request_url": url,
            "http_status": status,
            "response_bytes": len(body),
            "response_sha256": sha,
            "response_headers": headers_out,
            "origin_verified": urlparse_host_ok(url),
            "bar_count": count,
            "first_bar_date": first,
            "last_bar_date": last,
            "filename": f"symbols/{filename}",
        })
        if index < len(symbols) - 1:
            time.sleep(REQUEST_DELAY_SECONDS)

    report = {
        "source_id": SOURCE_ID,
        "endpoint_path": ENDPOINT_PATH,
        "source_url": SOURCE_URL,
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "symbol_count": len(symbols),
        "symbols_with_bars": sum(1 for p in page_reports if p["bar_count"] > 0),
        "request_errors": request_errors,
        "page_reports": page_reports,
        "calendar_claims_promoted": False,
        "canonical_promotion_allowed": False,
        "policy": "raw secondary-source capture only; first-bar dates are cross-check evidence, not canonical admission",
    }
    write_new_text(output_dir / "capture-report.json", 
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    write_new_text(output_dir / "SHA256SUMS", 
        "".join(f"{p['response_sha256']}  {p['filename']}\n"
                for p in page_reports if p["response_sha256"]),
        encoding="utf-8",
    )
    summary = [
        {k: p[k] for k in ("symbol", "http_status", "bar_count",
                           "first_bar_date", "last_bar_date", "response_sha256")}
        for p in page_reports
    ]
    write_new_text(output_dir / "parsed-history-summary.json", 
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report


def urlparse_host_ok(url: str) -> bool:
    from urllib.parse import urlparse
    parsed = urlparse(url)
    return parsed.scheme == "https" and parsed.hostname in OFFICIAL_HOSTS and parsed.port in (None, 443)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--classification", type=Path, required=True,
                        help="parsed-classification.json from the NEPSE classification capture")
    parser.add_argument("--symbols", type=Path, default=None,
                        help="optional newline-separated symbol subset")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    symbols = _symbol_list(args.classification)
    if args.symbols:
        wanted = {s.strip() for s in args.symbols.read_text().splitlines() if s.strip()}
        symbols = [s for s in symbols if s in wanted]
    report = capture(symbols, args.output_dir)
    print(json.dumps({k: report[k] for k in (
        "source_id", "retrieved_at_utc", "symbol_count", "symbols_with_bars",
        "request_errors")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

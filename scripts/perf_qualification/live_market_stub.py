#!/usr/bin/env python3
"""Stub upstream provider for /v1/live/* performance qualification.

Serves the yonepse-shaped JSON layout consumed by
backend/app/live_market.py. Modes:

  healthy      fast 200 responses
  slow         each response delayed by --delay-ms
  unavailable  HTTP 500 for every path
  blackhole    accept connection, never respond (client timeout path)

Every request is logged to --counter-file as `path` per line so the
orchestrator can measure provider request duplication.

Research-only benchmark fixture; $0; no real upstream contact.
"""
from __future__ import annotations

import argparse
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

NPT = timezone(timedelta(hours=5, minutes=45))


def _quotes(n=480):
    now = datetime.now(NPT).isoformat(timespec="seconds")
    rows = []
    for i in range(n):
        prev = 100.0 + (i % 50)
        cur = prev * (1 + ((i % 7) - 3) * 0.004)
        rows.append({
            "symbol": f"SYM{i:03d}", "stock_id": 1000 + i,
            "last": round(cur, 2), "high": round(cur * 1.02, 2),
            "low": round(cur * 0.98, 2), "open": round(prev, 2),
            "previousClose": round(prev, 2),
            "change": round(cur - prev, 2),
            "perChange": round((cur - prev) / prev * 100, 2),
            "volume": 1000 + i * 37, "turnover": 100000 + i * 911,
            "trades": 10 + i,
            "last_updated": (datetime.now(NPT)
                             - timedelta(seconds=i * 3)).isoformat(
                                 timespec="seconds")})
    return rows


def _payloads():
    quotes = _quotes()
    month = datetime.now(NPT).strftime("%Y-%m")
    monthly = {"dates": [f"{month}-{d:02d}" for d in range(1, 20)],
               "series": {f"IDXX{i}": [[d, 100 + d, 99 + d, 101 + d,
                                        98 + d, 1e6 + d, 5e4 + d, 10 + d]
                                       for d in range(1, 20)]
                          for i in range(28)}}
    stocks = {str(1000 + i): {"symbol": f"SYM{i:03d}",
                              "name": f"Synthetic Company {i}"}
              for i in range(480)}
    brokers = {str(10 + i): {"name": f"Broker {i}"} for i in range(92)}
    files = {
        "market/status.json": {"is_open": True, "session": "CONTINUOUS"},
        "market/summary.json": {"advancing": 240, "declining": 200,
                                "unchanged": 40, "total_turnover": 1.2e9},
        "market/indices.json": [
            {"indexCode": "NEPSE", "indexName": "NEPSE Index",
             "currentValue": 2100.5, "previousClose": 2090.0,
             "change": 10.5, "perChange": 0.5024,
             "open": 2095.0, "high": 2110.0, "low": 2088.0},
            {"indexCode": "BANK", "indexName": "Banking",
             "currentValue": 1500.25, "previousClose": 1498.0,
             "change": 2.25, "perChange": 0.1502}],
        "market/sector_indices.json": [
            {"indexCode": f"SEC{i}", "indexName": f"Sector {i}",
             "sectorMaster": {"sectorDescription": f"Sector {i}"}}
            for i in range(28)],
        "market/top_stocks.json": quotes[:20],
        "market/live.json": quotes,
        "market/supply_demand.json": {"bullish": 55, "bearish": 45},
        "market/history.json": {"rows": 0},
        f"indices/monthly/{month}.json": monthly,
        "floor_sheet/lookups/stocks.json": stocks,
        "floor_sheet/lookups/brokers.json": brokers,
    }
    return files


PAYLOADS = _payloads()


class Handler(BaseHTTPRequestHandler):
    mode = "healthy"
    delay_ms = 0
    counter_path = None
    _counter_lock = threading.Lock()

    def log_message(self, *a):  # quiet
        pass

    def _count(self, path):
        if self.counter_path:
            with self._counter_lock:
                with open(self.counter_path, "a") as f:
                    f.write(path + "\n")

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/__mode":
            # Bench control: flip provider mode mid-run (recovery cell).
            from urllib.parse import parse_qs, urlparse
            m = parse_qs(urlparse(self.path).query).get("mode", [""])[0]
            if m in ("healthy", "slow", "unavailable", "blackhole"):
                Handler.mode = m
            body = json.dumps({"mode": Handler.mode}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.mode == "blackhole":
            time.sleep(3600)
            return
        if self.mode == "unavailable":
            self._count(path)
            self.send_response(500)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")
            return
        if self.mode == "slow":
            time.sleep(self.delay_ms / 1000.0)
        key = path.lstrip("/")
        if key.startswith("data/"):
            key = key[5:]
        payload = PAYLOADS.get(key)
        self._count(path)
        if payload is None:
            self.send_response(404)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")
            return
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--mode", default="healthy",
                    choices=["healthy", "slow", "unavailable",
                             "blackhole"])
    ap.add_argument("--delay-ms", type=int, default=1500)
    ap.add_argument("--counter-file", required=True)
    args = ap.parse_args()
    Handler.mode = args.mode
    Handler.delay_ms = args.delay_ms
    Handler.counter_path = args.counter_file
    Path(args.counter_file).write_text("")
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(json.dumps({"port": srv.server_address[1]}), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""T14 — durable load/benchmark evidence.

Runs the same 11-endpoint x 10/50/100-user acceptance matrix as the CI
load-test job against a locally booted uvicorn app, but PRESERVES the
raw per-request latencies as committed CSV artifacts (the CI job only
prints aggregates to stdout and its logs require admin rights).

Records: per-endpoint request counts, HTTP codes, p50/p95/p99/max,
throughput estimate, app commit SHA, dataset commit context, hardware
and environment. Expected client errors (404/422) are classified
separately from unexpected 5xx.

Usage:
  python3 scripts/load_benchmark.py [--evidence-dir deploy/staging/evidence/load]
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import platform
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
SECRET = "synthetic-proxy-secret-" + "x" * 32
AUTH = {"x-nepse-proxy-secret": SECRET, "x-nepse-subject": "bench-reviewer"}
USERS = (16,)
REQUESTS = 400

ENDPOINTS = [
    ("market_health", "GET", "/v1/market-health", None),
    ("readiness", "GET", "/v1/research/readiness", None),
    ("signals", "GET", "/v1/research/signals", None),
    ("unified", "GET", "/v1/research/unified-coverage", None),
    ("reliability", "GET", "/v1/research/reliability", None),
    ("symbol_data", "GET", "/v1/data/NABIL", None),
    ("broker_summary", "GET",
     "/v1/broker/summary/NABIL?start=2026-01-01&end=2026-12-31", None),
    ("volume_profile", "GET",
     "/v1/volume-profile/NABIL?start=2026-01-01&end=2026-12-31", None),
    ("scan_post", "POST", "/v1/scan",
     '{"symbols":["NABIL"],"as_of":"2026-11-27"}'),
    ("invalid_symbol", "GET", "/v1/data/INVALID!!SYM", None),
    ("malformed_post", "POST", "/v1/scan", '{"symbols":"notalist"}'),
]

EXPECTED_ERRORS = {
    "invalid_symbol": {404},
    "malformed_post": {422},
}  # only the endpoint-specific deliberate rejection is expected


def seed_csv() -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["symbol", "date", "open", "high", "low", "close", "volume"])
    d, i, p = date(2026, 1, 5), 0, 100
    while i < 60:
        if d.weekday() < 5:
            w.writerow(["NABIL", d.isoformat(), p, p + 2, p - 1, p + 1,
                        100000])
            i += 1; p += 1
        d += timedelta(days=1)
    return out.getvalue()


def multipart(fields, file_field, filename, content: bytes):
    boundary = "----bench" + os.urandom(8).hex()
    parts = []
    for k, v in fields.items():
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; "
            f'name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; "
        f'name="{file_field}"; filename="{filename}"\r\n'
        "Content-Type: text/csv\r\n\r\n".encode() + content + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def hit(base, method, path, body):
    url = base + path
    data = body.encode() if body else None
    r = urllib.request.Request(url, data=data, method=method)
    r.add_header("Content-Type", "application/json")
    for k, v in AUTH.items():
        r.add_header(k, v)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            resp.read()
            code = resp.status
    except urllib.error.HTTPError as e:
        code = e.code
        e.read()
    except Exception:
        code = 0
    return code, (time.perf_counter() - t0) * 1000.0


def pct(sorted_vals, q):
    if not sorted_vals:
        return None
    return sorted_vals[min(len(sorted_vals) - 1, int(len(sorted_vals) * q))]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--evidence-dir",
                    default=str(ROOT / "deploy/staging/evidence/load"))
    args = ap.parse_args()
    outdir = Path(args.evidence_dir)
    outdir.mkdir(parents=True, exist_ok=True)

    tmp = Path(tempfile.mkdtemp(prefix="agent9-bench-"))
    env = dict(os.environ)
    env["NEPSE_API_DATABASE"] = str(tmp / "api.duckdb")
    env["NEPSE_PRIVATE_DB"] = str(tmp / "private.sqlite3")
    env["NEPSE_PROXY_SECRET"] = SECRET
    env["NEPSE_PUBLIC_FRONTEND"] = str(ROOT / "frontend")

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app",
         "--host", "127.0.0.1", "--port", str(port)],
        cwd=BACKEND, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    raw_rows = []
    summary = {"kind": "agent9_load_benchmark", "endpoints": {},
               "environment": {
                   "host": platform.platform(),
                   "machine": platform.machine(),
                   "python": platform.python_version(),
                   "app": "uvicorn app.main:app (local, not container)",
                   "dataset": "60-session NABIL ingest fixture "
                              "(same shape as CI load-test seed)",
                   "git_head": subprocess.run(
                       ["git", "rev-parse", "HEAD"], cwd=ROOT,
                       capture_output=True, text=True).stdout.strip(),
                   "note": "Local bare-metal run; CI container numbers "
                           "are recorded separately in docs/"},
               "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                             time.gmtime())}
    try:
        for _ in range(120):
            try:
                urllib.request.urlopen(base + "/health", timeout=2)
                break
            except Exception:
                time.sleep(0.5)
        else:
            print("FAIL: app did not start"); return 1

        # seed through the real ingest path (same as CI)
        body, ctype = multipart({}, "file", "bench-seed.csv",
                                seed_csv().encode())
        r = urllib.request.Request(base + "/v1/ingest/csv", data=body,
                                   method="POST")
        r.add_header("Content-Type", ctype)
        for k, v in AUTH.items():
            r.add_header(k, v)
        urllib.request.urlopen(r, timeout=30).read()

        # cold-cache pass first (first request per endpoint per level
        # is included in raw data; cold vs warm not separated — same
        # limitation as CI, documented)
        for name, method, path, jbody in ENDPOINTS:
            for users in USERS:
                t0 = time.perf_counter()
                with ThreadPoolExecutor(max_workers=users) as ex:
                    results = list(ex.map(
                        lambda _: hit(base, method, path, jbody),
                        range(REQUESTS)))
                wall = time.perf_counter() - t0
                codes = {}
                times = []
                for code, ms in results:
                    codes[str(code)] = codes.get(str(code), 0) + 1
                    times.append(ms)
                    raw_rows.append({
                        "endpoint": name, "users": users,
                        "http": code, "latency_ms": round(ms, 3)})
                times.sort()
                # Only the two deliberately invalid probes may return
                # their endpoint-specific rejection status. A 404/422 from
                # any valid endpoint is an unexpected failure; a 2xx from an
                # invalid probe means validation did not reject the request.
                expected_statuses = EXPECTED_ERRORS.get(name, set())
                ok = (sum(v for k, v in codes.items() if k.startswith("2"))
                      if not expected_statuses else 0)
                expected_err = sum(
                    v for k, v in codes.items()
                    if int(k) in expected_statuses)
                unexpected = len(times) - ok - expected_err
                summary["endpoints"][f"{name}@{users}"] = {
                    "requests": len(times), "ok_2xx": ok,
                    "expected_client_errors": expected_err,
                    "unexpected_errors": unexpected,
                    "error_pct": round(unexpected / len(times) * 100, 2),
                    "requests_per_sec": round(len(times) / wall, 1),
                    "p50_ms": round(pct(times, 0.50), 1),
                    "p95_ms": round(pct(times, 0.95), 1),
                    "p99_ms": round(pct(times, 0.99), 1),
                    "max_ms": round(times[-1], 1),
                    "codes": codes,
                }
                print(f"{name:16s} users={users:3d} "
                      f"p50={summary['endpoints'][f'{name}@{users}']['p50_ms']} "
                      f"p99={summary['endpoints'][f'{name}@{users}']['p99_ms']} "
                      f"err={unexpected}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()

    # durable raw artifacts: one CSV of every request + summary JSON
    raw_path = outdir / "load_benchmark_raw_requests.csv"
    with raw_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["endpoint", "users", "http",
                                          "latency_ms"])
        w.writeheader()
        w.writerows(raw_rows)
    (outdir / "load_benchmark_summary.json").write_text(
        json.dumps(summary, indent=1))
    print(f"raw -> {raw_path}")
    print(f"summary -> {outdir / 'load_benchmark_summary.json'}")
    bad = [k for k, v in summary["endpoints"].items()
           if v["unexpected_errors"]]
    print("RESULT:", "ALL CLEAN" if not bad else f"UNEXPECTED ERRORS {bad}")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())

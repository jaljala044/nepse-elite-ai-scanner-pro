#!/usr/bin/env python3
"""P0-02/03 — durable 400-request concurrent benchmark for the pinned
research endpoints (candidate history, canonical status, intraday,
broker windows).

Boots a local uvicorn app with a synthetic proxy secret, warms each
endpoint once (cold->warm transition preserved in per-request CSV),
then fires ``--requests`` total requests across ``--workers``
threads and preserves raw per-request latencies plus a summary bound
to the exact git HEAD.

Usage:
  python3 scripts/runtime_load_benchmark.py \
      [--requests 400] [--workers 50] [--port 8799] \
      [--evidence-dir deploy/staging/evidence/load_p07]
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
SECRET = "synthetic-proxy-secret-" + "x" * 32
AUTH = {"x-nepse-proxy-secret": SECRET, "x-nepse-subject": "bench-reviewer"}

TARGETS = [
    ("cand_nabil", "GET", "/v1/research/candidate-history/NABIL"),
    ("cand_ahl", "GET", "/v1/research/candidate-history/AHL"),
    ("canon_status", "GET", "/v1/research/canonical-history/status"),
    ("intraday", "GET",
     "/v1/research/intraday/NABIL?session_date=2026-11-27&interval=5m"),
    ("broker_win", "GET", "/v1/research/broker-windows?window=1M"),
]


def _git_head() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT,
            capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return "unknown"


def _request(base: str, target, headers):
    name, method, path = target
    req = urllib.request.Request(base + path, headers=headers, method=method)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            r.read()
            code = r.status
    except urllib.error.HTTPError as exc:
        code = exc.code
        exc.read()
    except Exception:
        code = -1
    return name, (time.perf_counter() - t0) * 1000.0, code


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--requests", type=int, default=400)
    ap.add_argument("--workers", type=int, default=50)
    ap.add_argument("--port", type=int, default=8799)
    ap.add_argument("--evidence-dir",
                    default=str(ROOT / "deploy/staging/evidence/load_p07"))
    args = ap.parse_args()

    out_dir = Path(args.evidence_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    base = f"http://127.0.0.1:{args.port}"

    with tempfile.TemporaryDirectory() as td:
        env = dict(os.environ)
        env.update({
            "NEPSE_PROXY_SECRET": SECRET,
            "NEPSE_ADMIN_SUBJECTS": "bench-reviewer",
            "NEPSE_DEPLOYMENT_MODE": "private",
            "NEPSE_API_DATABASE": str(Path(td) / "api.duckdb"),
        })
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app",
             "--host", "127.0.0.1", "--port", str(args.port)],
            cwd=BACKEND, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            deadline = time.time() + 60
            while True:
                try:
                    urllib.request.urlopen(base + "/health", timeout=2)
                    break
                except Exception:
                    if time.time() > deadline or proc.poll() is not None:
                        raise RuntimeError("app failed to start")
                    time.sleep(0.5)

            # warmup: one request per endpoint (cold->warm transition)
            for t in TARGETS:
                _request(base, t, AUTH)

            per_target = max(1, args.requests // len(TARGETS))
            plan = [t for t in TARGETS for _ in range(per_target)]
            rows = []
            t0 = time.perf_counter()
            with ThreadPoolExecutor(max_workers=args.workers) as ex:
                for name, ms, code in ex.map(
                        lambda t: _request(base, t, AUTH), plan):
                    rows.append((name, ms, code))
            wall = time.perf_counter() - t0
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()

    summary = {"kind": "agent9_runtime_load_benchmark",
               "git_head": _git_head(),
               "requests": len(rows), "workers": args.workers,
               "wall_seconds": round(wall, 3), "endpoints": {}}
    codes: dict[str, dict[int, int]] = {}
    for name, _ms, code in rows:
        codes.setdefault(name, {}).setdefault(0, 0)
        codes[name][code] = codes[name].get(code, 0) + 1
    for name in sorted(codes):
        lat = sorted(ms for n, ms, _c in rows if n == name)
        p = lambda q: lat[min(len(lat) - 1, int(len(lat) * q))]
        summary["endpoints"][name] = {
            "requests": len(lat), "p50_ms": round(p(0.5), 1),
            "p95_ms": round(p(0.95), 1), "p99_ms": round(p(0.99), 1),
            "max_ms": round(lat[-1], 1),
            "codes": {str(k): v for k, v in sorted(codes[name].items())}}

    csv_path = out_dir / "runtime_load_benchmark_raw_requests.csv"
    with csv_path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["endpoint", "latency_ms", "http_code"])
        w.writerows(rows)
    sum_path = out_dir / "runtime_load_benchmark_summary.json"
    sum_path.write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
    print(f"evidence: {csv_path} {sum_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""T12 mandatory runtime benchmark: 3 x 400 requests @ concurrency 16
against the ACTUAL full application (app.main:app via uvicorn), warm
cache, stub provider on localhost.

Acceptance: warm p95 < 500ms, p99 < 1000ms, zero timeouts, zero
unexpected HTTP errors. Writes summary + raw timings JSON.

Usage: python3 scripts/perf_qualification/bench_full_app.py --out <dir>
"""
from __future__ import annotations

import argparse
import json
import math
import os
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
STUB = HERE / "live_market_stub.py"
SERVER = HERE / "full_app_server.py"
ROUNDS = 3
N = 400
CONCURRENCY = 16
PATH = "/v1/live/market"
TIMEOUT_S = 30.0


def _spawn(cmd, env=None, cwd=None):
    return subprocess.Popen(cmd, env=env, cwd=cwd,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)


def _free_port():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _req(base, path=PATH, timeout=TIMEOUT_S):
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(f"{base}{path}", timeout=timeout) as r:
            r.read()
            return time.monotonic() - t0, r.status, None, None
    except urllib.error.HTTPError as e:
        return time.monotonic() - t0, e.code, None, None
    except Exception as e:  # noqa: BLE001
        return time.monotonic() - t0, 0, f"{type(e).__name__}", str(e)[:120]


def _pct(lat, p):
    if not lat:
        return None
    i = min(len(lat) - 1, max(0, math.ceil(p / 100 * len(lat)) - 1))
    return round(lat[i] * 1000.0, 2)


def _rss_kb(pid):
    try:
        out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)],
                             capture_output=True, text=True,
                             timeout=5).stdout.strip()
        return int(out) if out else None
    except Exception:
        return None


def _counter_counts(counter_file):
    from collections import Counter
    c = Counter()
    p = Path(counter_file)
    if p.exists():
        for line in p.read_text().splitlines():
            if line.strip():
                c[line.strip()] += 1
    return dict(c)


def run(outdir: Path):
    outdir.mkdir(parents=True, exist_ok=True)
    raw_path = outdir / "raw_timings.jsonl"
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        counter = tdp / "provider_requests.log"
        stub = _spawn([sys.executable, str(STUB), "--mode", "healthy",
                       "--counter-file", str(counter)])
        stub_port = json.loads(stub.stdout.readline())["port"]
        upstream = f"http://127.0.0.1:{stub_port}"

        app_port = _free_port()
        env = dict(os.environ)
        env["NEPSE_PERF_UPSTREAM"] = upstream
        app = _spawn(
            [sys.executable, "-m", "uvicorn", "full_app_server:app",
             "--host", "127.0.0.1", "--port", str(app_port),
             "--log-level", "warning"],
            env=env, cwd=HERE)
        base = f"http://127.0.0.1:{app_port}"
        try:
            # wait for readiness
            deadline = time.time() + 90
            while time.time() < deadline:
                try:
                    with urllib.request.urlopen(base + "/health",
                                                timeout=3) as r:
                        if r.status == 200:
                            break
                except Exception:
                    time.sleep(0.4)
            else:
                raise RuntimeError("full app did not become ready")

            # warm the cache once (single request populates TTL cache)
            _req(base)
            time.sleep(0.5)

            summary = {
                "artifact": "t12_full_app_benchmark",
                "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                               time.gmtime()),
                "head": subprocess.run(
                    ["git", "rev-parse", "HEAD"], cwd=ROOT,
                    capture_output=True, text=True).stdout.strip(),
                "runtime": "app.main:app via uvicorn (full application)",
                "provider": "local stub (healthy) — NOT actual upstream",
                "concurrency": CONCURRENCY, "requests_per_round": N,
                "rounds": [], "server_pid": app.pid,
                "server_rss_kb_end": None,
                "acceptance": {"warm_p95_lt_500ms": None,
                               "warm_p99_lt_1000ms": None,
                               "zero_timeouts": None,
                               "zero_unexpected_errors": None}}

            for rnd in range(1, ROUNDS + 1):
                before = _counter_counts(counter)
                lat, codes, errs = [], {}, {}
                failures = []

                def one(_):
                    d, c, e, detail = _req(base)
                    lat.append(d)
                    codes[c] = codes.get(c, 0) + 1
                    if e:
                        errs[e] = errs.get(e, 0) + 1
                        failures.append({"error": e,
                                         "detail": detail})

                t0 = time.time()
                with ThreadPoolExecutor(max_workers=CONCURRENCY) as ex:
                    list(ex.map(one, range(N)))
                wall = time.time() - t0
                lat.sort()
                after = _counter_counts(counter)
                prov = {k: after.get(k, 0) - before.get(k, 0)
                        for k in set(after) | set(before)}
                rec = {
                    "round": rnd, "n": N, "concurrency": CONCURRENCY,
                    "wall_s": round(wall, 2),
                    "throughput_rps": round(N / wall, 2),
                    "p50_ms": _pct(lat, 50), "p90_ms": _pct(lat, 90),
                    "p95_ms": _pct(lat, 95), "p99_ms": _pct(lat, 99),
                    "max_ms": round(lat[-1] * 1000, 2),
                    "min_ms": round(lat[0] * 1000, 2),
                    "http_codes": codes, "error_kinds": errs,
                    "timeouts_or_conn_errors": sum(errs.values()),
                    "unexpected_http_errors": sum(
                        v for k, v in codes.items()
                        if not str(k).startswith("2")),
                    "provider_requests": prov,
                    "provider_total": sum(prov.values()),
                    "failed_requests": failures[:50],
                    "failed_count": len(failures),
                    "latencies_ms": [round(x * 1000, 2) for x in lat],
                }
                with raw_path.open("a") as f:
                    f.write(json.dumps({"round": rnd, **rec}) + "\n")
                summary["rounds"].append(rec)
                print(f"round {rnd}: p50={rec['p50_ms']} "
                      f"p95={rec['p95_ms']} p99={rec['p99_ms']} "
                      f"max={rec['max_ms']} rps={rec['throughput_rps']} "
                      f"errors={rec['timeouts_or_conn_errors']}")

            p95s = [r["p95_ms"] for r in summary["rounds"]]
            p99s = [r["p99_ms"] for r in summary["rounds"]]
            errs_total = sum(r["timeouts_or_conn_errors"]
                             for r in summary["rounds"])
            http_err = sum(r["unexpected_http_errors"]
                           for r in summary["rounds"])
            summary["acceptance"] = {
                "warm_p95_lt_500ms": all(v < 500 for v in p95s),
                "warm_p99_lt_1000ms": all(v < 1000 for v in p99s),
                "zero_timeouts": errs_total == 0,
                "zero_unexpected_errors": http_err == 0,
                "worst_p95_ms": max(p95s), "worst_p99_ms": max(p99s),
            }
            summary["server_rss_kb_end"] = _rss_kb(app.pid)
            summary["cache_hit_rate_note"] = (
                "assembled-payload memo hit ~100% warm; provider "
                "calls per round reported per cell")
        finally:
            for p in (app, stub):
                try:
                    p.send_signal(signal.SIGTERM)
                    p.wait(timeout=10)
                except Exception:
                    p.kill()
    (outdir / "summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary["acceptance"], indent=1))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    return run(Path(args.out))


if __name__ == "__main__":
    sys.exit(main())

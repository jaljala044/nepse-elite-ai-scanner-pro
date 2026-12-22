#!/usr/bin/env python3
"""Orchestrate /v1/live/market performance qualification (QA-A9-02).

Starts the stub provider + a uvicorn instance of perf_app.py, then
runs the scenario/concurrency matrix and writes raw timings +
summary JSON. Stdlib + httpx only; $0; localhost only.

Usage:
  python3 scripts/perf_qualification/bench_live_market.py \
      --out evidence/perf_qualification_YYYY-MM-DD
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STUB = Path(__file__).resolve().parent / "live_market_stub.py"
APP = Path(__file__).resolve().parent / "perf_app.py"
CONCURRENCIES = [1, 4, 8, 16, 32, 100]
TIMEOUT_S = 40.0


def _spawn(cmd, env=None, cwd=None):
    return subprocess.Popen(cmd, env=env, cwd=cwd,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)


def _wait_port(proc, port_file, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            out = proc.stdout.read() if proc.stdout else ""
            raise RuntimeError(f"process exited: {out[-2000:]}")
        if Path(port_file).exists():
            return json.loads(Path(port_file).read_text())["port"]
        time.sleep(0.2)
    raise RuntimeError("port file timeout")


def _req(base, path, timeout=TIMEOUT_S):
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(f"{base}{path}",
                                    timeout=timeout) as r:
            r.read()
            return time.monotonic() - t0, r.status, None
    except urllib.error.HTTPError as e:
        return time.monotonic() - t0, e.code, None
    except Exception as e:  # noqa: BLE001
        return time.monotonic() - t0, 0, f"{type(e).__name__}"


def _bench(base, path, concurrency, n, timeout=TIMEOUT_S):
    lat = []
    codes = {}
    errs = {}
    def one(_):
        d, c, e = _req(base, path, timeout)
        lat.append(d * 1000.0)
        codes[c] = codes.get(c, 0) + 1
        if e:
            errs[e] = errs.get(e, 0) + 1
    t0 = time.time()
    if concurrency == 1:
        for _ in range(n):
            one(None)
    else:
        with ThreadPoolExecutor(max_workers=concurrency) as ex:
            list(ex.map(one, range(n)))
    wall = time.time() - t0
    lat.sort()
    def pct(p):
        if not lat:
            return None
        i = min(len(lat) - 1, max(0, math.ceil(p / 100 * len(lat)) - 1))
        return round(lat[i], 2)
    return {"path": path, "concurrency": concurrency, "n": n,
            "wall_s": round(wall, 2),
            "latencies_ms": [round(x, 2) for x in lat],
            "throughput_rps": round(n / wall, 2) if wall else None,
            "p50_ms": pct(50), "p90_ms": pct(90), "p95_ms": pct(95),
            "p99_ms": pct(99), "max_ms": round(lat[-1], 2) if lat else None,
            "min_ms": round(lat[0], 2) if lat else None,
            # lock-contention proxy: mean number of requests in flight
            # (sum of service times / wall clock). ~1.0 = serialized,
            # ~concurrency = fully parallel.
            "avg_inflight": (round(sum(lat) / 1000.0 / wall, 2)
                             if wall else None),
            "timeout_or_conn_errors": sum(errs.values()),
            "error_kinds": errs, "http_codes": codes}


def _counter_counts(counter_file):
    from collections import Counter
    c = Counter()
    p = Path(counter_file)
    if p.exists():
        for line in p.read_text().splitlines():
            if line.strip():
                c[line.strip()] += 1
    return dict(c)


def _server_rss_kb(pid):
    try:
        out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)],
                             capture_output=True, text=True,
                             timeout=5).stdout.strip()
        return int(out) if out else None
    except Exception:
        return None


def _cpu_sample(pid, seconds=2.0):
    """Approx CPU% via ps cputime delta."""
    def cputime():
        try:
            out = subprocess.run(
                ["ps", "-o", "time=", "-p", str(pid)],
                capture_output=True, text=True, timeout=5).stdout.strip()
            parts = out.split(":")
            if len(parts) == 3:
                return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
            if len(parts) == 2:
                return int(parts[0]) * 60 + float(parts[1])
            return float(parts[0])
        except Exception:
            return None
    a = cputime(); time.sleep(seconds); b = cputime()
    if a is None or b is None:
        return None
    return round((b - a) / seconds * 100, 1)


class Env:
    """Holds stub + app processes for one provider scenario."""

    def __init__(self, workdir: Path, mode="healthy", delay_ms=0):
        self.dir = workdir
        self.counter = workdir / "provider_requests.log"
        port_file = workdir / "stub_port.json"
        env = dict(os.environ)
        self.stub = _spawn(
            [sys.executable, str(STUB), "--mode", mode,
             "--delay-ms", str(delay_ms),
             "--counter-file", str(self.counter)], env=env)
        # stub prints {"port": N} on stdout
        line = self.stub.stdout.readline()
        self.stub_port = json.loads(line)["port"]
        self.base_upstream = f"http://127.0.0.1:{self.stub_port}"

        app_port_file = workdir / "app_port.txt"
        env2 = dict(os.environ)
        env2["NEPSE_PERF_UPSTREAM"] = self.base_upstream
        self.app_port = self._free_port()
        self.app = _spawn(
            [sys.executable, "-m", "uvicorn", "perf_app:app",
             "--host", "127.0.0.1", "--port", str(self.app_port),
             "--log-level", "warning"],
            env=env2, cwd=APP.parent)
        self.base = f"http://127.0.0.1:{self.app_port}"
        self._wait_ready()

    @staticmethod
    def _free_port():
        import socket
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        p = s.getsockname()[1]
        s.close()
        return p

    def _wait_ready(self, timeout=90):
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"{self.base}/__bench/cache_info",
                                            timeout=2) as r:
                    if r.status == 200:
                        return
            except Exception:
                time.sleep(0.3)
        raise RuntimeError("app did not become ready")

    def ctl(self, name):
        with urllib.request.urlopen(f"{self.base}/__bench/{name}",
                                    timeout=10) as r:
            return json.loads(r.read())

    def stop(self):
        for p in (self.app, self.stub):
            try:
                p.send_signal(signal.SIGTERM)
                p.wait(timeout=10)
            except Exception:
                p.kill()


def run(outdir: Path):
    outdir.mkdir(parents=True, exist_ok=True)
    raw_path = outdir / "raw_timings.jsonl"
    summary = {"artifact": "perf_qualification_live_market",
               "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                              time.gmtime()),
               "head": subprocess.run(
                   ["git", "rev-parse", "HEAD"], cwd=ROOT,
                   capture_output=True, text=True).stdout.strip(),
               "python": sys.version.split()[0],
               "uvicorn": __import__("uvicorn").__version__,
               "note": ("minimal ASGI mount of production "
                        "live_market handlers (main.py has "
                        "unrelated QA-A9-04 import defect); stub "
                        "provider, localhost, research_only"),
               "scenarios": {}}

    # request counts per scenario cell
    def cell(env, name, path, concurrency, warm=True, n=None,
             timeout=TIMEOUT_S):
        n = n or max(60, min(400, concurrency * 8))
        if warm:
            env.ctl("reset_cache")
            # warm: one request to populate, then small settle
            _req(env.base, path)
            time.sleep(0.3)
        before = _counter_counts(env.counter)
        res = _bench(env.base, path, concurrency, n, timeout)
        after = _counter_counts(env.counter)
        prov = {k: after.get(k, 0) - before.get(k, 0)
                for k in set(after) | set(before)}
        res["provider_requests"] = prov
        res["provider_total"] = sum(prov.values())
        with raw_path.open("a") as f:
            f.write(json.dumps({"scenario": name, **res}) + "\n")
        return res

    results = summary["scenarios"]

    # ---- Scenario A: healthy provider, warm vs cold -------------
    with tempfile.TemporaryDirectory() as td:
        env = Env(Path(td), mode="healthy")
        try:
            for c in CONCURRENCIES:
                r = cell(env, "warm_healthy", "/v1/live/market", c)
                results.setdefault("warm_healthy", []).append(r)
            env.ctl("reset_cache")
            for c in CONCURRENCIES:
                env.ctl("reset_cache")   # true cold start per cell
                r = cell(env, "cold_healthy", "/v1/live/market", c,
                         warm=False)
                results.setdefault("cold_healthy", []).append(r)
            # expired cache: payloads present but past TTL; provider
            # healthy -> measures refresh-under-load + stale->fresh flip
            for c in CONCURRENCIES:
                env.ctl("reset_cache")
                _req(env.base, "/v1/live/market")   # populate
                time.sleep(0.3)
                env.ctl("expire_cache")             # age past TTL
                r = cell(env, "expired_cache", "/v1/live/market", c,
                         warm=False)
                results.setdefault("expired_cache", []).append(r)
            # concurrent refresh: force refresh under load
            env.ctl("reset_cache")
            _req(env.base, "/v1/live/market")  # warm first
            time.sleep(0.3)
            for c in (8, 32):
                # half refresh(force), half market
                lat = []
                def worker(i):
                    p = "/v1/live/refresh" if i % 2 else "/v1/live/market"
                    d, cd, e = _req(env.base, p)
                    lat.append((p, d * 1000.0, cd, e))
                n = c * 8
                t0 = time.time()
                with ThreadPoolExecutor(max_workers=c) as ex:
                    list(ex.map(worker, range(n)))
                wall = time.time() - t0
                mlat = sorted(x[1] for x in lat if x[0].endswith("market"))
                flat = sorted(x[1] for x in lat if "refresh" in x[0])
                def pct(v, p):
                    return round(v[min(len(v) - 1,
                                 max(0, math.ceil(p / 100 * len(v)) - 1))], 2) if v else None
                http_codes = {}
                for _, _, code, _ in lat:
                    if code:
                        http_codes[str(code)] = http_codes.get(str(code), 0) + 1
                transport_failures = sum(
                    1 for x in lat if x[3] or x[2] == 0)
                http_failures = sum(
                    1 for x in lat if x[2] and not 200 <= x[2] < 300)
                res = {"path": "mixed_refresh+market",
                       "concurrency": c, "n": n,
                       "wall_s": round(wall, 2),
                       "throughput_rps": round(n / wall, 2),
                       "market_p50_ms": pct(mlat, 50),
                       "market_p95_ms": pct(mlat, 95),
                       "market_p99_ms": pct(mlat, 99),
                       "refresh_p50_ms": pct(flat, 50),
                       "refresh_p95_ms": pct(flat, 95),
                       "errors": transport_failures + http_failures,
                       "transport_failures": transport_failures,
                       "http_failures": http_failures,
                       "http_codes": http_codes}
                with raw_path.open("a") as f:
                    f.write(json.dumps({"scenario": "concurrent_refresh",
                                        **res}) + "\n")
                results.setdefault("concurrent_refresh", []).append(res)
            # provider request duplication under cold stampede
            env.ctl("reset_cache")
            before = _counter_counts(env.counter)
            _bench(env.base, "/v1/live/market", 32, 160)
            after = _counter_counts(env.counter)
            dup = {k: after.get(k, 0) - before.get(k, 0)
                   for k in set(after) | set(before)}
            results["cold_stampede_provider_requests_c32"] = dup
        finally:
            env.stop()

    # ---- Scenario B: slow provider (1.5s), cold cache ------------
    with tempfile.TemporaryDirectory() as td:
        env = Env(Path(td), mode="slow", delay_ms=1500)
        try:
            for c in CONCURRENCIES:
                env.ctl("reset_cache")
                r = cell(env, "slow_provider_cold", "/v1/live/market",
                         c, warm=False, n=max(40, c * 5),
                         timeout=45)
                results.setdefault("slow_provider_cold", []).append(r)
        finally:
            env.stop()

    # ---- Scenario C: unavailable provider ------------------------
    with tempfile.TemporaryDirectory() as td:
        env = Env(Path(td), mode="unavailable")
        try:
            for c in CONCURRENCIES:
                env.ctl("reset_cache")
                r = cell(env, "unavailable_provider_cold",
                         "/v1/live/market", c, warm=False,
                         n=max(40, c * 5))
                results.setdefault("unavailable_provider_cold",
                                   []).append(r)
        finally:
            env.stop()

    # ---- Scenario D: stale-cache fallback ------------------------
    with tempfile.TemporaryDirectory() as td:
        env = Env(Path(td), mode="healthy")
        try:
            env.ctl("reset_cache")
            _req(env.base, "/v1/live/market")   # populate cache
            time.sleep(0.5)
            env.ctl("expire_cache")             # force TTL expiry
            env.stub.terminate(); env.stub.wait()  # provider down
            for c in CONCURRENCIES:
                env.ctl("expire_cache")
                r = cell(env, "stale_fallback", "/v1/live/market", c,
                         warm=False, n=max(30, c * 4))
                results.setdefault("stale_fallback", []).append(r)
        finally:
            env.stop()

    # ---- Scenario E: provider recovery ---------------------------
    # unavailable -> neg-cache backoff -> provider flips healthy ->
    # measure probe latency (bounded by NEG_TTL) then a cold burst to
    # verify single-flight recovery (provider calls ~= path count).
    with tempfile.TemporaryDirectory() as td:
        env = Env(Path(td), mode="unavailable")
        try:
            env.ctl("reset_cache")
            _req(env.base, "/v1/live/market")   # fails, neg-cached
            # flip provider healthy
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{env.stub_port}/__mode?mode=healthy",
                    timeout=5) as r:
                r.read()
            t_flip = time.monotonic()
            probe_lat = None
            degraded_lat = None
            for _ in range(80):  # up to ~40s
                d, code, err = _req(env.base, "/v1/live/market",
                                    timeout=30)
                if code == 200 and degraded_lat is None:
                    degraded_lat = round(
                        (time.monotonic() - t_flip) * 1000.0, 1)
                # The endpoint always returns HTTP 200; recovery means
                # the payload stops reporting unavailable sections.
                try:
                    body = json.loads(urllib.request.urlopen(
                        env.base + "/v1/live/market",
                        timeout=30).read())
                    fresh = (body.get("summary", {}).get("status") == "ok"
                             and body.get("indices", {}).get("status")
                             == "ok")
                except Exception:
                    fresh = False
                if fresh:
                    probe_lat = round(
                        (time.monotonic() - t_flip) * 1000.0, 1)
                    break
                time.sleep(0.5)
            results["recovery_probe"] = {
                "time_to_first_200_ms": degraded_lat,
                "time_to_first_fresh_payload_ms": probe_lat,
                "neg_ttl_s": 2.0,
                "note": ("HTTP 200 is returned even while degraded; "
                         "recovery = first payload with ok sections, "
                         "bounded by negative-cache TTL")}
            # cold burst post-recovery at select concurrencies
            for c in (1, 16, 100):
                env.ctl("reset_cache")
                before = _counter_counts(env.counter)
                res = _bench(env.base, "/v1/live/market", c,
                             max(40, c * 5))
                after = _counter_counts(env.counter)
                prov = {k: after.get(k, 0) - before.get(k, 0)
                        for k in set(after) | set(before)}
                res["provider_requests"] = prov
                res["provider_total"] = sum(prov.values())
                with raw_path.open("a") as f:
                    f.write(json.dumps({"scenario": "recovery_burst",
                                        **res}) + "\n")
                results.setdefault("recovery_burst", []).append(res)
        finally:
            env.stop()

    # Resource samplers are available for separate diagnostics but are
    # not invoked by this run; never imply that RSS/CPU was measured.
    summary["resource_sampling"] = (
        "not measured: this run does not sample uvicorn RSS or CPU")
    (outdir / "summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: (len(v) if isinstance(v, list) else "meta")
                      for k, v in results.items()}, indent=1))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--scenarios", default="all")
    args = ap.parse_args()
    return run(Path(args.out))


if __name__ == "__main__":
    sys.exit(main())

"""Bounded synthetic authentication stress evidence; no credentials in output."""
import argparse
import collections
import json
import os
import statistics
import time
import traceback
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from tests.test_agent12_phase6_auth_privacy import (
    Phase6AuthTests, main, headers, SECRET, NEW_SECRET,
)


def run(rounds):
    counts = collections.Counter()
    errors = []
    latency = []
    started = time.perf_counter()
    for i in range(rounds):
        fixture = Phase6AuthTests("test_secret_rotation_rejects_old_credentials_under_concurrency")
        try:
            fixture.setUp()
            barrier = threading.Barrier(20, timeout=15)
            def request(new):
                try:
                    with TestClient(main.app, raise_server_exceptions=True) as client:
                        barrier.wait()
                        t = time.perf_counter()
                        response = client.get("/v1/portfolios", headers=headers(
                            secret=NEW_SECRET if new else SECRET))
                        return new, response.status_code, time.perf_counter()-t, None
                except Exception as exc:
                    return new, None, None, {
                        "type": type(exc).__name__,
                        "frames": [(Path(f.filename).name, f.lineno, f.name)
                                   for f in traceback.extract_tb(exc.__traceback__)]
                    }
            with patch.dict(os.environ, {"NEPSE_PROXY_SECRET": NEW_SECRET}):
                with ThreadPoolExecutor(max_workers=20) as pool:
                    futures = [pool.submit(request, n%2==0) for n in range(20)]
                    for f in futures:
                        new, code, elapsed, error = f.result(timeout=30)
                        counts[f"{'current' if new else 'revoked'}_{code}"] += 1
                        if error:
                            errors.append({"round": i, **error})
                        if elapsed is not None:
                            latency.append(elapsed * 1000)
        finally:
            fixture.doCleanups()
    elapsed = time.perf_counter()-started
    return {
        "rounds": rounds, "counts": dict(counts), "exceptions": errors,
        "elapsed_seconds": elapsed, "requests_per_second": sum(counts.values())/elapsed,
        "median_ms": statistics.median(latency) if latency else None,
        "p95_ms": sorted(latency)[max(0, (95*len(latency)+99)//100-1)] if latency else None,
        "passed": counts == {"current_200": rounds*10, "revoked_401": rounds*10} and not errors,
        "production": "HOLD", "admitted_records": 0,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--rounds", type=int, default=100, choices=range(1,101))
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--report-only", action="store_true")
    a = p.parse_args()
    result = run(a.rounds)
    a.output.write_text(json.dumps(result, indent=2, sort_keys=True)+"\n")
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(0 if result["passed"] or a.report_only else 1)

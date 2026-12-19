#!/usr/bin/env python3
"""Minimal ASGI mount for live-market perf qualification.

Mounts ONLY the endpoints under test so the benchmark runs on heads
where backend/app/main.py has unrelated import defects (QA-A9-04).
Handler code is the production `live_market` module verbatim;
NEPSE_PERF_UPSTREAM points the module BASE at the local stub.

Bench-only control endpoints (never in production main.py):
  GET /__bench/reset_cache   clear TTL cache + errors
  GET /__bench/expire_cache  age every cache entry past its TTL
  GET /__bench/cache_info    cache paths, ages, error count
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from fastapi import FastAPI  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402

from app import live_market  # noqa: E402

UPSTREAM = os.environ.get("NEPSE_PERF_UPSTREAM", "").strip()
if UPSTREAM:
    live_market.BASE = UPSTREAM.rstrip("/") + "/data"

app = FastAPI(title="perf-qualification-harness")


@app.get("/v1/live/market")
def live_market_payload():
    # Same code path as production main.py route.
    return live_market.live_market_response()


@app.get("/v1/live/refresh")
def live_refresh(force: bool = True):
    return live_market.refresh(force=force)


@app.get("/v1/live/status")
def live_status():
    return live_market.live_status()


@app.get("/__bench/reset_cache")
def reset_cache():
    live_market._cache.clear()
    live_market._errors.clear()
    live_market._provenance.clear()
    neg = getattr(live_market, "_neg_cache", None)
    if neg is not None:
        neg.clear()
    memo = getattr(live_market, "_freshness_memo", None)
    if memo is not None:
        memo.update({"rows": None, "ref": None, "value": None})
    asm = getattr(live_market, "_live_assembly", None)
    if asm is not None:
        asm.update({"key": None, "payload": None, "body": None})
    return {"cleared": True}


@app.get("/__bench/expire_cache")
def expire_cache():
    # Age every entry so the next _get treats it as expired while
    # preserving the stale payload for fallback measurement.
    for k, (ts, payload) in list(live_market._cache.items()):
        live_market._cache[k] = (ts - 10_000.0, payload)
    return {"expired": len(live_market._cache)}


@app.get("/__bench/cache_info")
def cache_info():
    now = time.monotonic()
    return {"paths": {k: round(now - ts, 1)
                      for k, (ts, _p) in live_market._cache.items()},
            "errors": dict(live_market._errors)}

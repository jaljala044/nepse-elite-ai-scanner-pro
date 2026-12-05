#!/usr/bin/env python3
"""Full application server for T12 mandatory runtime benchmark.

Serves the REAL `app.main:app` (not the minimal perf mount) with only
`live_market.BASE` redirected at the local stub provider. Everything
else — middleware, routes, serialization — is production code.

Run: NEPSE_PERF_UPSTREAM=http://127.0.0.1:<stub>/data \
     uvicorn full_app_server:app --host 127.0.0.1 --port <port>
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app import live_market  # noqa: E402

_upstream = os.environ.get("NEPSE_PERF_UPSTREAM", "").strip()
if _upstream:
    live_market.BASE = _upstream.rstrip("/") + "/data"

from app import main  # noqa: E402,F401  (import side-effect: full app)

app = main.app

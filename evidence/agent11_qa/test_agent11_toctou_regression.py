#!/usr/bin/env python3
"""Agent 11 deterministic TOCTOU regression tests for PR #599 @aa5e079e.

Reproduces the verify-then-fetch race WITHOUT threads by intercepting the
row fetch: the read guard (fingerprint + receipt checks) completes first,
an external writer then commits a mutation, and the fetch reads the
post-mutation state. Also covers ABA cache-poisoning and the five typed
columns omitted from both fingerprint and receipt digest.

Run against the PR #599 worktree:
  AGENT11_BACKEND=/tmp/pr599b-wt/backend \
  python3 evidence/agent11_qa/test_agent11_toctou_regression.py
"""
import os, sys, tempfile, json
from pathlib import Path

BACKEND = Path(os.environ.get(
    "AGENT11_BACKEND",
    Path(__file__).resolve().parents[2] / "backend"))
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("NEPSE_API_DATABASE", tempfile.mktemp(suffix=".duckdb"))

import duckdb
import app.storage as s

DB = os.environ["NEPSE_API_DATABASE"]
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (" — " + str(detail) if detail else ""))


def mkresult(gen="gen-t", rel="rel-t", dates=("2026-01-05", "2026-02-01"), sym="TST"):
    bars = [{"security_id": sym, "symbol": sym, "date": d,
             "open": "100.00", "high": "105.00", "low": "99.00",
             "close": "104.00", "volume": "1000", "evidence_id": "ev",
             "available_at": "2026-01-02T00:00:00+00:00"} for d in dates]
    return {"status": "LOADED", "bars": bars, "bundle_id": "b-" + gen,
            "dataset_sha256": "f" * 64,
            "verdict": {"release_id": rel, "generation_id": gen,
                        "bundle_id": "b-" + gen}}


def fresh():
    for d in (s.GENERATION_DATA, s.GENERATION_SYMBOL_DATA, s.GENERATION_VERIFIED):
        d.clear()
    con = duckdb.connect(DB)
    for t in ("gen_historical_ohlcv", "gen_activation_cutoff",
              "gen_import_verification", "generation_state", "generation_imports"):
        con.execute(f"DROP TABLE IF EXISTS {t}")
    con.close()


def seed():
    s.persist_generation(mkresult())
    a = s.activate_generation("rel-t", "gen-t",
                              decision_cutoff="2026-03-01T00:00:00+00:00")
    assert a["status"] == "activated", a


def mutate(sql, params):
    con = duckdb.connect(DB)
    con.execute(sql, params)
    con.close()


def drop_row_caches(gen="gen-t"):
    """Force the next read through the DB fetch path while keeping the
    verified fingerprint warm — the realistic cold-cache/warm-proof state."""
    s.GENERATION_DATA.pop(gen, None)
    for k in [k for k in s.GENERATION_SYMBOL_DATA if k[0] == gen]:
        s.GENERATION_SYMBOL_DATA.pop(k, None)


# ---------- T1: deterministic verify->fetch TOCTOU ----------
fresh(); seed()
r = s.get_generation_data("gen-t", "TST")          # warm fingerprint+full cache
assert r["status"] == "ok"
drop_row_caches()                                  # keep GENERATION_VERIFIED warm

orig_fetch = s._load_symbol_from_db
def racing_fetch(gen_id, symbol, cutoff_day=None):
    # external writer commits BETWEEN guard verification and row fetch
    mutate("UPDATE gen_historical_ohlcv SET close=999.99 "
           "WHERE generation_id=? AND trading_date='2026-01-05'", [gen_id])
    return orig_fetch(gen_id, symbol, cutoff_day=cutoff_day)

s._load_symbol_from_db = racing_fetch
try:
    r = s.get_generation_data("gen-t", "TST")
finally:
    s._load_symbol_from_db = orig_fetch
served = [row["close"] for row in r.get("rows", [])]
check("T1 tampered rows not served as ok",
      not (r.get("status") == "ok" and 999.99 in served),
      f"status={r.get('status')} closes={served}")

# ---------- T2: ABA — restore DB, poisoned symbol cache persists ----------
# DB holds close=999.99; restore original bytes:
mutate("UPDATE gen_historical_ohlcv SET close=104.00 WHERE generation_id='gen-t'", [])
drop_row_caches()
# poison the symbol cache the way a raced fetch would have
s.GENERATION_SYMBOL_DATA[("gen-t", "TST")] = [
    {"date": "2026-01-05", "open": 1.0, "high": 1.0, "low": 1.0,
     "close": 777.0, "volume": 1},
    {"date": "2026-02-01", "open": 1.0, "high": 1.0, "low": 1.0,
     "close": 777.0, "volume": 1}]
r = s.get_generation_data("gen-t", "TST")
served = [row["close"] for row in r.get("rows", [])]
check("T2 poisoned symbol cache evicted when fingerprint re-verified",
      not (r.get("status") == "ok" and 777.0 in served),
      f"status={r.get('status')} closes={served}")

# ---------- T3: five omitted typed columns undetected ----------
fresh(); seed()
s.get_generation_data("gen-t", "TST")
for col, val in [("adjusted_close", "111.11"), ("turnover", "222.22"),
                 ("trades_count", "7"), ("schema_version", "'9.9'"),
                 ("created_at_utc", "TIMESTAMP '2020-01-01 00:00:00+00'")]:
    try:
        mutate(f"UPDATE gen_historical_ohlcv SET {col}={val} "
               "WHERE generation_id='gen-t'", [])
        r = s.get_generation_data("gen-t", "TST")
        detected = r.get("status") != "ok"
        check(f"T3 {col} mutation detected", detected,
              f"status={r.get('status')}")
    except Exception as e:
        check(f"T3 {col} mutation detected", False, f"exc {type(e).__name__}")

# ---------- T4: concurrent tamper window (statistical) ----------
import threading, time, collections
fresh(); seed()
s.get_generation_data("gen-t", "TST")
out = collections.Counter(); bad = []
stop = False
def reader():
    while not stop:
        r = s.get_generation_data("gen-t", "TST")
        out[r.get("status")] += 1
        if r.get("status") == "ok":
            for row in r.get("rows", []):
                if row["close"] != 104.0:
                    bad.append(row["close"])
def writer():
    i = 0
    while not stop:
        mutate("UPDATE gen_historical_ohlcv SET close=? WHERE generation_id='gen-t'",
               [999.0 if i % 2 else 104.0])
        i += 1; time.sleep(0.003)
ths = [threading.Thread(target=reader) for _ in range(6)] + [threading.Thread(target=writer)]
[t.start() for t in ths]; time.sleep(6); stop = True
[t.join() for t in ths]
check("T4 zero tampered-price ok-responses", len(bad) == 0,
      f"outcomes={dict(out)} tampered_served={len(bad)}")

print("\n%d/%d checks passed" % (sum(1 for _, c, _ in RESULTS if c), len(RESULTS)))
sys.exit(0 if all(c for _, c, _ in RESULTS) else 1)

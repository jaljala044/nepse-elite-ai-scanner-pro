#!/usr/bin/env python3
"""T05/T06 local qualification: persistent generation lifecycle and
certified-data preservation against an isolated DuckDB.

Evidence retained under --evidence-dir (default: sibling
evidence_t05_t06/). Uses only synthetic bundles; admitted_records=0.

Covers:
  - import -> activate -> readback -> rollback -> reimport
  - restart recovery (fresh interpreter reads generation_state)
  - concurrent readers during activation
  - concurrent lifecycle operations
  - payload-conflict rejection (failed-import safety)
  - D7: certified daily_ohlcv + storage.DATA byte-identical before/after
  - D8: overlapping symbol/date keys never overwritten; rollback keeps
    generation rows for audit while serving nothing
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(REPO / "backend" / "tests"))

EVIDENCE = {"checks": [], "failures": []}


def check(name, ok, detail=""):
    EVIDENCE["checks"].append({"name": name, "ok": bool(ok),
                               "detail": str(detail)[:400]})
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))
    if not ok:
        EVIDENCE["failures"].append(name)


def sha256_obj(obj) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def dump_table(con, table, where="1=1", order="1"):
    rows = con.execute(
        f"SELECT * FROM {table} WHERE {where} ORDER BY {order}").fetchall()
    cols = [d[0] for d in con.description]
    return [{c: (str(v) if v is not None else None) for c, v in zip(cols, r)}
            for r in rows]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--evidence-dir", default=str(
        REPO.parent / "agent9-t05-t06-evidence"))
    args = ap.parse_args()
    ev_dir = Path(args.evidence_dir)
    ev_dir.mkdir(parents=True, exist_ok=True)

    tmp = Path(tempfile.mkdtemp(prefix="t05t06_", dir=str(ev_dir)))
    db_path = tmp / "isolated_api.duckdb"
    os.environ["NEPSE_API_DATABASE"] = str(db_path)

    import duckdb
    from test_canonical_history_consumer import (
        build_bundle, _write_keyring, OHLCV, LEDGER, _write_approval)
    from app.canonical_history_consumer import load_certified_ohlcv_bars
    from app import storage
    from app.database import connect

    repo = tmp / "repo"
    ext = tmp / "keys"
    kr = _write_keyring(ext)
    os.environ["NEPSE_OPERATOR_KEYRING"] = str(kr)
    os.environ.pop("NEPSE_RELEASE_GATE_APPROVAL", None)

    # ---- seed certified rows overlapping the generation fixture ---------
    # AAA 2026-01-05..12 exist in both certified store and generation.
    con = connect()
    con.execute("BEGIN TRANSACTION")
    certified_rows = [
        ("AAA", "2026-01-05", 88.0, 95.0, 87.0, 94.0, 5000),
        ("AAA", "2026-01-06", 94.0, 99.0, 93.0, 98.0, 6000),
        ("AAA", "2026-01-07", 109.0, 115.0, 108.0, 114.0, 7000),
        ("BBB", "2026-01-05", 50.0, 55.0, 49.0, 54.0, 3000),
    ]
    for s, d, o, h, l, c, v in certified_rows:
        con.execute(
            "INSERT INTO daily_ohlcv VALUES (?,?,?,?,?,?,?,?) "
            "ON CONFLICT DO NOTHING",
            [s, d, o, h, l, c, v, "seed_batch"])
    con.execute("COMMIT")
    con.close()

    # storage.DATA was loaded at import (before seeding) -> reload state
    # the way the app does on startup.
    from app.database import load_state
    storage.DATA, storage.IMPORTS = load_state()

    def certified_snapshot():
        c = connect()
        try:
            return {
                "daily_ohlcv": dump_table(
                    c, "daily_ohlcv", order="symbol, trading_date"),
                "data": {s: [{k: (str(v) if not isinstance(v, str) else v)
                              for k, v in r.items()} for r in rows]
                         for s, rows in sorted(storage.DATA.items())},
            }
        finally:
            c.close()

    before = certified_snapshot()
    before_hash = sha256_obj(before)
    check("certified_seed_present", len(before["daily_ohlcv"]) == 4,
          f"rows={len(before['daily_ohlcv'])}")

    # ---- import generation ----------------------------------------------
    bp = build_bundle(repo)
    loaded = load_certified_ohlcv_bars(
        bp, repo, keyring_path=kr,
        decision_cutoff="2026-02-01T00:00:00+00:00")
    check("bundle_loaded", loaded["status"] == "LOADED",
          loaded.get("reasons"))
    gen = loaded["verdict"]["generation_id"]
    rel = loaded["verdict"]["release_id"]

    p1 = storage.persist_generation(loaded)
    check("import_persisted", p1["status"] == "imported",
          p1.get("batch_id"))

    # idempotent re-import
    p2 = storage.persist_generation(loaded)
    check("reimport_idempotent", p2["status"] == "already_imported")

    # payload-conflict rejection: same generation_id, different bar values
    mutated_ohlcv = OHLCV.replace(
        "AAA,1,2026-01-05,100,105,99,104,1000",
        "AAA,1,2026-01-05,101,106,100,105,1000")
    bp2 = build_bundle(repo, ohlcv=mutated_ohlcv, ledger=LEDGER)
    loaded2 = load_certified_ohlcv_bars(
        bp2, repo, keyring_path=kr,
        decision_cutoff="2026-02-01T00:00:00+00:00")
    check("conflict_bundle_loaded", loaded2["status"] == "LOADED",
          loaded2.get("reasons"))
    p3 = storage.persist_generation(loaded2)
    check("payload_conflict_rejected",
          p3["status"] == "rejected"
          and "generation_payload_conflict" in p3.get("reasons", []),
          p3.get("reasons"))

    # ---- activation with concurrent readers ------------------------------
    readers_ok = []
    reader_completed = []
    worker_errors = []
    stop = threading.Event()

    def reader():
        reads = 0
        try:
            while not stop.is_set():
                r = storage.get_generation_data(gen)
                reads += 1
                readers_ok.append(r.get("status") in ("ok", "not_activated"))
            reader_completed.append(reads)
            if reads == 0:
                worker_errors.append("reader_completed_without_observation")
        except BaseException as exc:
            worker_errors.append(f"reader:{type(exc).__name__}:{exc}")

    threads = [threading.Thread(target=reader, daemon=True)
               for _ in range(8)]
    for t in threads:
        t.start()

    a_results = []

    def activator():
        try:
            a_results.append(storage.activate_generation(rel, gen))
        except BaseException as exc:
            worker_errors.append(f"activator:{type(exc).__name__}:{exc}")

    ats = [threading.Thread(target=activator) for _ in range(4)]
    for t in ats:
        t.start()
    for t in ats:
        t.join()
    stop.set()
    for t in threads:
        t.join()

    statuses = {r["status"] for r in a_results}
    check("concurrent_activate_safe",
          len(a_results) == len(ats) and not worker_errors
          and statuses <= {"activated", "already_activated"}
          and "activated" in statuses,
          f"results={len(a_results)}/{len(ats)} statuses={statuses} errors={worker_errors}")
    check("readers_never_crashed", not worker_errors
          and len(reader_completed) == len(threads)
          and all(n > 0 for n in reader_completed)
          and bool(readers_ok) and all(readers_ok),
          f"reads={len(readers_ok)} completed={len(reader_completed)}/{len(threads)} "
          f"errors={worker_errors}")

    # activated readback
    d = storage.get_generation_data(gen, "AAA")
    check("activated_readback", d["status"] == "ok" and d["rows"],
          f"rows={len(d.get('rows', []))}")
    # BBB ledger rows are BLOCKED -> correctly quarantined; only AAA serves.
    check("generation_isolated_symbols",
          set(storage.get_generation_data(gen)["symbols"]) == {"AAA"},
          str(storage.get_generation_data(gen).get("symbols")))

    # ---- D7/D8: certified preservation with overlap ----------------------
    mid = certified_snapshot()
    check("certified_identical_after_activate",
          sha256_obj(mid) == before_hash,
          f"hash {before_hash[:12]} vs {sha256_obj(mid)[:12]}")
    # overlapping key AAA/2026-01-05: certified open must remain 88.0
    # even though the generation bar for the same key has open=100.
    overlap = [r for r in mid["daily_ohlcv"]
               if r["symbol"] == "AAA" and r["trading_date"] == "2026-01-05"]
    check("overlap_values_preserved",
          len(overlap) == 1 and float(overlap[0]["open"]) == 88.0,
          str(overlap))

    # ---- rollback ---------------------------------------------------------
    rb = storage.rollback_generation(rel, gen)
    check("rollback_ok", rb["status"] == "rolled_back", rb.get("status"))
    d2 = storage.get_generation_data(gen)
    check("post_rollback_not_served", d2["status"] == "not_activated",
          d2.get("status"))
    rb2 = storage.rollback_generation(rel, gen)
    check("rollback_idempotent", rb2["status"] == "already_rolled_back")

    # Re-import after rollback must remain idempotent and must not silently
    # reactivate the rolled-back generation.
    p4 = storage.persist_generation(loaded)
    check("reimport_after_rollback_idempotent",
          p4.get("status") == "already_imported", p4.get("status"))

    # generation rows preserved for audit
    c = connect()
    n = c.execute("SELECT COUNT(*) FROM gen_historical_ohlcv "
                  "WHERE generation_id=?", [gen]).fetchone()[0]
    c.close()
    check("generation_rows_preserved", n == p1["records_count"],
          f"rows={n}")

    after = certified_snapshot()
    check("certified_identical_after_rollback",
          sha256_obj(after) == before_hash)

    # ---- restart recovery (fresh interpreter) -----------------------------
    code = (
        "import os,sys;"
        "backend,db_path,generation_id=sys.argv[1:4];"
        "os.environ['NEPSE_API_DATABASE']=db_path;"
        "sys.path.insert(0,backend);"
        "from app import storage;"
        "from app.database import connect;"
        "con=connect();"
        "row=con.execute('SELECT status FROM generation_state "
        "WHERE generation_id=?',[generation_id]).fetchone();"
        "con.close();"
        "d=storage.get_generation_data(generation_id);"
        "print(row[0] if row else 'MISSING', d['status'])")
    out = subprocess.run(
        [sys.executable, "-c", code, str(REPO / "backend"),
         str(db_path), str(gen)],
        capture_output=True, text=True, timeout=120)
    line = out.stdout.strip().splitlines()[-1] if out.stdout.strip() else ""
    check("restart_recovery", line == "rolled_back not_activated",
          f"stdout={line!r} stderr={out.stderr[-200:]!r}")

    # ---- summary ----------------------------------------------------------
    EVIDENCE["db_path"] = str(db_path)
    EVIDENCE["generation_id"] = gen
    EVIDENCE["bundle"] = str(bp)
    EVIDENCE["certified_hash_before"] = before_hash
    EVIDENCE["certified_hash_after"] = sha256_obj(after)
    ev_file = ev_dir / "t05_t06_evidence.json"
    ev_file.write_text(json.dumps(EVIDENCE, indent=2, default=str))
    print(f"\nEvidence: {ev_file}")
    print(f"DB retained: {db_path}")
    if EVIDENCE["failures"]:
        print("FAILURES:", EVIDENCE["failures"])
        return 1
    print(f"ALL {len(EVIDENCE['checks'])} CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

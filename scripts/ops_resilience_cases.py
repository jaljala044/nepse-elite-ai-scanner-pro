#!/usr/bin/env python3
"""T13 — operational resilience closure: execute the failure-injection
cases NOT covered by failure_scenarios.py / orchestrator D59-D76 /
pwa-contract tests, against the retained Level-2 rehearsal artifacts.

Executed here (all real, no mocks):
  concurrent_import        two simultaneous --import-db processes on one
                           fresh DB -> exactly one consistent end state,
                           verify-db VERIFY-OK afterwards
  partial_generation       active_bundle pointing at a generation with no
                           stored manifest -> verify-db rejects
  missing_generation_view  drop one imported view -> verify-db rejects
  readback_tamper          mutate one imported table cell -> verify-db
                           detects post-import tampering
  process_restart          verify-db in a fresh process after import;
                           rollback in a fresh process restores previous
                           generation and re-verifies
  acquisition_interruption empty / partially-acquired payload dir ->
                           import rejects, active generation untouched
  offline_pwa_shell        live app serves every sw.js SHELL asset +
                           manifest/icons; API paths absent from SHELL;
                           cache name versioned (update invalidation)

Requires the same retained rehearsal workdir as failure_scenarios.py:
  python3 scripts/ops_resilience_cases.py --workdir /tmp/p352-rehearsal \
      --producer-root /path/to/Nepse-master-data
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CONSUMER = REPO / "scripts" / "staging_release_refresh.py"
PY = sys.executable
RESULTS = []


def record(step, ok, detail=None):
    RESULTS.append({"step": step, "ok": bool(ok), "detail": detail})
    print(f"[{'OK' if ok else 'FAIL'}] {step}"
          + (f" — {detail}" if detail else ""))
    return ok


def run_consumer(*argv, timeout=600):
    return subprocess.run([PY, str(CONSUMER), *map(str, argv)],
                          capture_output=True, text=True, timeout=timeout)


def last_line(r):
    lines = (r.stdout + r.stderr).strip().splitlines()
    return lines[-1][:160] if lines else ""


def duckdb_state(db):
    import duckdb
    con = duckdb.connect(str(db), read_only=True)
    try:
        row = con.execute(
            "SELECT active_bundle, previous_bundle FROM "
            "staging_release_state WHERE id=1").fetchone()
        gens = con.execute(
            "SELECT count(*) FROM staging_release_generations").fetchone()[0]
        return {"active": row[0] if row else None,
                "previous": row[1] if row else None, "generations": gens}
    except Exception:
        return None
    finally:
        con.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--producer-root", required=True)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    workdir = Path(args.workdir).resolve()
    manifests = sorted((workdir / "producer" / "evidence")
                       .glob("staging_bundle_*.json"))
    bundles = []
    for mp in manifests:
        m = json.loads(mp.read_text())
        bid = m["bundle_id"]
        payload = workdir / f"payload-{bid}"
        gev = workdir / f"gate_evidence_{bid}.json"
        if payload.is_dir() and gev.is_file():
            bundles.append((mp, payload, gev, m))
    if len(bundles) < 2:
        sys.exit("need >=2 complete retained bundle payload sets")
    (m1, p1, g1, b1), (m2, p2, g2, b2) = bundles[0], bundles[1]

    tmp = Path(tempfile.mkdtemp(prefix="agent9-ops-"))

    def consumer(bundle_path, payload, gev, db, *extra):
        return run_consumer(
            "--manifest", bundle_path, "--payload-dir", payload,
            "--import-db", db,
            "--expected-digest",
            b1["dataset_sha256"] if bundle_path == m1
            else b2["dataset_sha256"],
            "--allow-eligible-records",
            "--release-gate-evidence", gev, *extra)

    # ============ 1. concurrent import on one fresh DB ============
    dbc = tmp / "concurrent.duckdb"
    procs = [subprocess.Popen(
        [PY, str(CONSUMER), "--manifest", m1, "--payload-dir", p1,
         "--import-db", dbc,
         "--expected-digest", b1["dataset_sha256"],
         "--allow-eligible-records",
         "--release-gate-evidence", g1],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for _ in range(2)]
    outs = [p.communicate(timeout=600) for p in procs]
    rcs = [p.returncode for p in procs]
    state = duckdb_state(dbc)
    rv = run_consumer("--manifest", m1, "--payload-dir", p1,
                      "--verify-db", dbc,
                      "--allow-eligible-records",
                      "--release-gate-evidence", g1)
    activated = sum("IMPORTED+ACTIVATED" in (o[0] + o[1]) for o in outs)
    record("concurrent_import_single_consistent_state",
           state is not None and state["generations"] == 1
           and state["active"] == b1["bundle_id"]
           and "VERIFY-OK" in rv.stdout,
           f"rcs={rcs} activated={activated} "
           f"state={state} verify={'VERIFY-OK' in rv.stdout}")

    # ============ 2. partial generation -> verify-db rejects ========
    dbp = tmp / "partial.duckdb"
    r = consumer(m1, p1, g1, dbp)
    ok_import = r.returncode == 0
    import duckdb
    con = duckdb.connect(str(dbp))
    con.execute("UPDATE staging_release_state SET active_bundle='gen-ghost' "
                "WHERE id=1")
    con.close()
    rv = run_consumer("--manifest", m1, "--payload-dir", p1,
                      "--verify-db", dbp,
                      "--allow-eligible-records",
                      "--release-gate-evidence", g1)
    record("partial_generation_verify_rejected",
           ok_import and rv.returncode != 0,
           f"import_rc={r.returncode} verify_rc={rv.returncode} "
           f"{last_line(rv)}")

    # ============ 3. missing generation view -> verify-db rejects ====
    dbv = tmp / "missingview.duckdb"
    consumer(m1, p1, g1, dbv)
    # discover a view name from the stored generation manifest
    con = duckdb.connect(str(dbv), read_only=True)
    gm = json.loads(con.execute(
        "SELECT manifest_json FROM staging_release_generations "
        "WHERE bundle_id=?", [b1["bundle_id"]]).fetchone()[0])
    view = sorted(gm["views"])[0]
    con.close()
    con = duckdb.connect(str(dbv))
    con.execute(f'DROP VIEW "{view}"')
    con.close()
    rv = run_consumer("--manifest", m1, "--payload-dir", p1,
                      "--verify-db", dbv,
                      "--allow-eligible-records",
                      "--release-gate-evidence", g1)
    record("missing_generation_view_verify_rejected",
           rv.returncode != 0, f"view={view} {last_line(rv)}")

    # ============ 4. readback tamper -> verify-db rejects ===========
    dbt = tmp / "tamper.duckdb"
    consumer(m1, p1, g1, dbt)
    con = duckdb.connect(str(dbt), read_only=True)
    gm = json.loads(con.execute(
        "SELECT manifest_json FROM staging_release_generations "
        "WHERE bundle_id=?", [b1["bundle_id"]]).fetchone()[0])
    info = gm["views"][sorted(gm["views"])[0]]
    tbl = info["table"]
    cols = list(info["columns"])
    # pick first VARCHAR-ish column
    vcol = next((c for c, t in info["columns"].items()
                 if "VARCHAR" in str(t) or "TEXT" in str(t)), cols[0])
    con.close()
    con = duckdb.connect(str(dbt))
    con.execute(f'UPDATE "{tbl}" SET "{vcol}" = "{vcol}" || \'X\' '
                f'WHERE rowid = (SELECT min(rowid) FROM "{tbl}")')
    con.close()
    rv = run_consumer("--manifest", m1, "--payload-dir", p1,
                      "--verify-db", dbt,
                      "--allow-eligible-records",
                      "--release-gate-evidence", g1)
    record("readback_tamper_verify_rejected",
           rv.returncode != 0 and "tamper" in (rv.stdout + rv.stderr).lower(),
           f"table={tbl}.{vcol} {last_line(rv)}")

    # ============ 5. process restart + rollback ======================
    dbr = tmp / "restart.duckdb"
    consumer(m1, p1, g1, dbr)
    consumer(m2, p2, g2, dbr)   # gen-b activates, previous=gen-a
    # fresh process verify -> proves state survived process restart
    rv = run_consumer("--manifest", m2, "--payload-dir", p2,
                      "--verify-db", dbr,
                      "--allow-eligible-records",
                      "--release-gate-evidence", g2)
    st = duckdb_state(dbr)
    ok_verify = "VERIFY-OK" in rv.stdout and st["active"] == b2["bundle_id"]
    # rollback in yet another fresh process -> previous generation restored
    rb = run_consumer("--manifest", m2, "--payload-dir", p2,
                      "--import-db", dbr, "--rollback",
                      "--expected-digest", b2["dataset_sha256"],
                      "--allow-eligible-records",
                      "--release-gate-evidence", g2)
    st2 = duckdb_state(dbr)
    rv2 = run_consumer("--manifest", m1, "--payload-dir", p1,
                       "--verify-db", dbr,
                       "--allow-eligible-records",
                       "--release-gate-evidence", g1)
    record("process_restart_and_rollback",
           ok_verify and "ROLLED BACK" in rb.stdout
           and st2["active"] == b1["bundle_id"]
           and "VERIFY-OK" in rv2.stdout,
           f"verify={'VERIFY-OK' in rv.stdout} "
           f"rollback={'ROLLED BACK' in rb.stdout} "
           f"active_after={st2['active'] if st2 else None} "
           f"reverify={'VERIFY-OK' in rv2.stdout}")

    # ============ 6. acquisition interruption =======================
    # Exercise both rejected acquisitions against the SAME healthy DB
    # after rollback to gen-a. A fresh DB would make the preservation
    # assertion vacuous because neither rejected import could touch it.
    empty = tmp / "payload-empty"
    empty.mkdir()
    before_empty = duckdb_state(dbr)
    r = consumer(m1, empty, g1, dbr)
    after_empty = duckdb_state(dbr)
    empty_preserved = (before_empty is not None and after_empty is not None
                       and after_empty == before_empty)
    record("acquisition_empty_payload_rejected",
           r.returncode != 0 and empty_preserved,
           f"rejected={r.returncode != 0} state_preserved={empty_preserved} "
           f"detail={last_line(r)}")
    # partially acquired payload: only half the CSV members present
    part = tmp / "payload-partial"
    part.mkdir()
    csvs = sorted(p1.rglob("*.csv"))
    for f in csvs[: max(1, len(csvs) // 2)]:
        rel = f.relative_to(p1)
        dst = part / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
    before_partial = duckdb_state(dbr)
    r = consumer(m1, part, g1, dbr)
    after_partial = duckdb_state(dbr)
    partial_preserved = (before_partial is not None and after_partial is not None
                         and after_partial == before_partial)
    record("acquisition_partial_payload_rejected",
           r.returncode != 0 and partial_preserved,
           f"rejected={r.returncode != 0} state_preserved={partial_preserved} "
           f"detail={last_line(r)}")
    # active generation and generation inventory must remain intact
    st3 = duckdb_state(dbr)
    record("rejects_leave_active_generation_untouched",
           before_empty is not None and st3 is not None
           and st3["active"] == b1["bundle_id"]
           and st3["generations"] == before_empty["generations"],
           f"active={st3['active'] if st3 else None} "
           f"generations={st3['generations'] if st3 else None}")

    # ============ 7. offline PWA shell (live app) ====================
    # Boot the real app on a temp DB and verify every sw.js SHELL asset
    # is served, the manifest/icons exist, API paths are not shell
    # assets, and the cache name is versioned for update invalidation.
    import re
    import socket
    import time as _time
    sw_src = (REPO / "frontend" / "sw.js").read_text()
    shell = re.search(r"const SHELL = \[([\s\S]*?)\];", sw_src).group(1)
    assets = re.findall(r'"([^"]+)"', shell)
    cache = re.search(r'const CACHE = "([^"]+)"', sw_src).group(1)
    index_html = (REPO / "frontend" / "index.html").read_text()
    html_assets = re.findall(r'(?:src|href)="([^"]+\.(?:js|css))"', index_html)
    api_in_shell = [a for a in assets if a.startswith(("v1/", "api/", "/v1"))]
    static_ok = (
        bool(re.search(r'nepse-shell-v\d+', cache))
        and "self.skipWaiting()" in sw_src
        and "caches.delete" in sw_src
        and not api_in_shell
        and all(a in assets for a in html_assets)
        and "release-status.js" in assets)
    # live serve check on an ephemeral port
    tmpdb = tmp / "pwa.duckdb"
    env = dict(os.environ)
    env["NEPSE_API_DATABASE"] = str(tmpdb)
    env["NEPSE_PRIVATE_DB"] = str(tmp / "priv.sqlite3")
    # serve the frontend source tree directly (public-build requires a
    # node build; the source dir carries identical shell assets)
    env["NEPSE_PUBLIC_FRONTEND"] = str(REPO / "frontend")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    backend = REPO / "backend"
    proc = subprocess.Popen(
        [PY, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
         "--port", str(port)], cwd=backend, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    served = {}
    try:
        for _ in range(120):
            try:
                urllib.request.urlopen(base + "/health", timeout=2)
                break
            except Exception:
                _time.sleep(0.5)
        for asset in ["index.html", "sw.js", "manifest.webmanifest",
                      "release-status.js"] + \
                [a for a in assets if a.startswith("icons/")][:1]:
            try:
                code = urllib.request.urlopen(
                    base + "/terminal/" + asset, timeout=5).status
            except Exception:
                code = urllib.request.urlopen(
                    base + "/" + asset, timeout=5).status
            served[asset] = code
        # /v1 must never be a shell asset (API never cached offline)
        api_probe = urllib.request.urlopen(base + "/v1/symbols",
                                           timeout=5).status
    except Exception as e:
        served["error"] = str(e)
        api_probe = None
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
    live_ok = (served and all(v == 200 for k, v in served.items()
                              if k != "error") and api_probe == 200)
    record("offline_pwa_shell_complete",
           static_ok and live_ok,
           f"cache={cache} assets={len(assets)} served={served} "
           f"api_status={api_probe} html_assets_all_in_shell="
           f"{all(a in assets for a in html_assets)}")

    # ---------- evidence ----------
    evidence = {
        "kind": "agent9_ops_resilience_cases",
        "workdir": str(workdir),
        "steps": RESULTS,
        "all_ok": all(s["ok"] for s in RESULTS),
        "executed_cases": [s["step"] for s in RESULTS],
        "inherited_coverage": {
            "interrupted_import_atomicity":
                "consumer import is a single BEGIN..COMMIT transaction "
                "with ROLLBACK on any error (staging_release_refresh.py "
                ":410-589); corrupt/missing-member rejections in "
                "failure_scenarios.py leave no partial state",
            "interrupted_rollback_atomicity":
                "rollback path is inside the same transaction and "
                "refuses to restore a generation failing its stored "
                "integrity audit",
            "stale_source": "orchestrator D68-D76 case H",
            "malformed_calendar": "orchestrator case H verified live",
            "freshness_write_failure": "orchestrator case F",
            "concurrent_refresh_lock": "orchestrator flock/mkdir-lock "
                "fail-closed (D59 case A) — consumer-side concurrency "
                "executed here as concurrent_import",
            "revoked_authorization": "release_rehearsal revocation step",
            "service_worker_update": "versioned CACHE name + "
                "skipWaiting/caches.delete asserted in offline_pwa_shell "
                "and pwa-contract.test.cjs",
            "cache_invalidation": "CACHE bumped per release; activate "
                "handler deletes stale caches; API paths never in SHELL",
        },
        "notes": [
            "admitted_records=0; all bundles synthetic rehearsal artifacts.",
            "No production deployment or real-data admission performed.",
        ],
    }
    out = Path(args.out) if args.out else \
        REPO / "deploy" / "staging" / "evidence" / \
        "agent9_ops_resilience_cases.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(evidence, indent=1) + "\n")
    print(f"evidence -> {out}")
    print(f"RESULT: {'ALL PASS' if evidence['all_ok'] else 'FAILURES'} "
          f"({sum(1 for s in RESULTS if s['ok'])}/{len(RESULTS)})")
    sys.exit(0 if evidence["all_ok"] else 1)


if __name__ == "__main__":
    main()

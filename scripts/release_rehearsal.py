#!/usr/bin/env python3
"""Continuous synthetic authenticated release rehearsal (Agent 9, TASK 02).

Executes ONE end-to-end release workflow across both repositories with
identical artifact hashes at every hop:

  signed authorization (p166.v1 HMAC gate approval, synthetic key)
    -> record admission -> certification -> immutable generation
    -> staging bundle (nepse-release-manifest/2)
    -> typed DuckDB import (scripts/staging_release_refresh.py)
    -> verify-db + SQL/API readback -> static PWA asset serving
    -> second generation switch -> consumer rollback
    -> revocation (producer refuses re-activation) -> tamper rejection

Everything is synthetic: fixtures are generated in a temp dir, the
signing key is a throwaway rehearsal key, admitted_records stays 0 and
no real owner approval is created or consumed.

Usage:
  python3 scripts/release_rehearsal.py \
      --producer-root /path/to/Nepse-master-data \
      [--workdir DIR] [--keep]

Requires: python3.11+, duckdb (for the consumer import step).
"""
import argparse
import csv
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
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


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_consumer(*argv):
    return subprocess.run(
        [PY, str(CONSUMER), *map(str, argv)],
        capture_output=True, text=True, timeout=600)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--producer-root", required=True,
                    help="Nepse-master-data checkout containing tools/")
    ap.add_argument("--workdir", default=None)
    ap.add_argument("--keep", action="store_true",
                    help="keep the synthetic workdir")
    args = ap.parse_args()

    prod = Path(args.producer_root).resolve()
    tools = prod / "tools"
    for needed in ("canonical_release.py",
                   "p154_capture_attestation.py",
                   "p166_admission_integration.py"):
        if not (tools / needed).is_file():
            sys.exit(f"producer tool missing: {tools/needed}")

    workdir = Path(args.workdir) if args.workdir else Path(
        tempfile.mkdtemp(prefix="agent9-rehearsal-"))
    workdir.mkdir(parents=True, exist_ok=True)
    print(f"rehearsal workdir: {workdir}")

    sys.path.insert(0, str(tools))
    cr = load_module("canonical_release", tools / "canonical_release.py")
    p154 = load_module("p154_capture_attestation",
                       tools / "p154_capture_attestation.py")

    # ---------- synthetic producer root ----------
    troot = workdir / "producer"
    for d in ("evidence", "calendar", "security_master", "releases"):
        (troot / d).mkdir(parents=True, exist_ok=True)

    with open(troot / "calendar/trading_calendar.csv", "w",
              newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "status"])
        for d in ["2015-01-01", "2015-01-02", "2016-01-04"]:
            w.writerow([d, "verified_open"])

    with open(troot / "security_master/security_master.csv", "w",
              newline="") as f:
        w = csv.writer(f)
        w.writerow(["security_id", "symbol", "isin", "instrument_type",
                    "permitted_to_trade", "active_status",
                    "lifecycle_valid_from", "lifecycle_valid_to",
                    "first_executed_trade_date"])
        w.writerow(["1", "REH", "NPREH", "equity", "Y", "A",
                    "2015-01-01", "", "2015-01-01"])

    # staged source payload for certification provenance
    src = workdir / "src"
    src.mkdir(exist_ok=True)
    cols = ["d", "o", "h", "l", "c", "ltp", "vwap", "vol", "to", "dp"]
    rows = [["2015-01-01", 100, 101, 99, 100.5, 100.5, 100.4, 1000,
             100500, 0.5],
            ["2015-01-02", 100.5, 102, 100, 101.5, 101.5, 101, 800,
             81200, 1.0]]
    payload = {"symbol": "REH", "cols": cols, "rows": rows}
    (src / "REH.json").write_text(json.dumps(payload))
    prov_sha = sha256_file(src / "REH.json")

    asg = troot / "evidence/admission_tier_assignments_reh.csv"
    with open(asg, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["candidate_set", "symbol", "trade_date",
                    "security_id", "price_basis", "tier", "reasons"])
        for d in ["2015-01-01", "2015-01-02"]:
            w.writerow(["reh", "REH", d, "1", "raw",
                        "A_VERIFIED_PENDING_RELEASE", "x"])
        w.writerow(["reh", "REH", "2015-01-02", "1", "adj",
                    "D_QUARANTINED", "x"])

    cand = troot / "evidence/admission_candidates_reh.csv"
    with open(cand, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["candidate_set", "security_id", "symbol",
                    "trade_date", "price_basis", "open", "high",
                    "low", "close", "volume", "source_id",
                    "source_record", "provenance_ref",
                    "captured_at", "available_at"])
        for i, d in enumerate(["2015-01-01", "2015-01-02"]):
            o, h, l, c = rows[i][1:5]
            v = rows[i][7]
            w.writerow(["reh", "1", "REH", d, "raw", o, h, l, c, v,
                        "reh_src", str(i + 1),
                        f"{prov_sha}:REH.json",
                        "2026-11-29T00:00:00+00:00",
                        "2026-11-30T00:00:00+00:00"])
        w.writerow(["reh", "1", "REH", "2015-01-02", "adj", "100",
                    "101", "99", "100.5", "800", "reh_src", "3",
                    "", "", ""])

    (troot / "evidence/p254_scanner_data_contract.json").write_text(
        json.dumps({"kind": "scanner_data_contract", "version": "test"}))
    reg = {"kind": "release_dependency_registry", "dependencies": {
        "scanner_contract": {
            "head_sha": None,
            "artifact_path": "evidence/p254_scanner_data_contract.json",
            "artifact_sha256": sha256_file(
                troot / "evidence/p254_scanner_data_contract.json"),
            "acceptance_status": "accepted_local", "required": True}}}
    (troot / "evidence/release_dependency_registry_reh.json"
     ).write_text(json.dumps(reg))

    tiers = {"report": {"reviewed": 3, "tiers": {"A": 2, "D": 1},
                        "admitted": 0}}
    tp = troot / "evidence/exception_admission_tiers_reh.json"
    tp.write_text(json.dumps(tiers))
    req = {"schema_version": 1, "kind": "release_gate_request",
           "tier_report": "exception_admission_tiers_reh.json",
           "tier_report_sha256": sha256_file(tp),
           "tier_assignments": [{"name": asg.name,
                                 "sha256": sha256_file(asg)}]}
    (troot / "evidence/release_gate_request_reh.json"
     ).write_text(json.dumps(req))

    # ---------- synthetic operator keyring + signed authorization ----
    keydir = workdir / "keys"
    keydir.mkdir(exist_ok=True)
    syn_key = bytes.fromhex("42" * 32)
    syn_kid = p154.key_id(syn_key)
    keyring = keydir / "keyring.json"
    keyring.write_text(json.dumps({"keys": [
        {"key_id": syn_kid, "key_hex": syn_key.hex()}]}))
    os.environ["NEPSE_OPERATOR_KEYRING"] = str(keyring)
    os.environ["NEPSE_CERT_SOURCE_DIRS"] = str(src)

    payload = {"decision": "APPROVED",
               "request_sha256": req["tier_report_sha256"],
               "methodology_version": "release_gate.v1",
               "reviewer": "SYNTHETIC_REHEARSAL",
               "decided_at": "2026-12-03T00:00:00+00:00",
               "rationale": "synthetic rehearsal — not an owner approval"}
    appr = {"kind": "release_gate_approval",
            "attestation": {
                "attestation_version": "p166.v1",
                "signer_key_id": syn_kid,
                "payload": payload,
                "signature": p154.sign(payload, syn_key)}}
    appr_path = troot / "evidence/release_gate_approval.json"
    appr_path.write_text(json.dumps(appr))
    approval_sha = sha256_file(appr_path)
    record("signed authorization (p166.v1 HMAC, synthetic key)", True,
           f"key_id={syn_kid[:16]}… approval_sha256={approval_sha[:16]}…")

    adm = {"schema_version": 1, "kind": "release_admission",
           "request": "release_gate_request_reh.json",
           "tier_report": "exception_admission_tiers_reh.json",
           "tier_report_sha256": req["tier_report_sha256"],
           "approval_sha256": approval_sha,
           "admitted": 2}
    adm_path = troot / "evidence/release_admission_reh.json"
    adm_path.write_text(json.dumps(adm))
    record("record admission artifact", True,
           f"admitted={adm['admitted']} (fixture scope; dataset "
           "admitted_records stays 0)")

    out = troot / "releases"

    def build_verify_certify_bundle(stamp):
        b = cr.cmd_build(troot, adm_path, out, stamp)
        if not record(f"build generation rel-{stamp}", b["ok"],
                      b.get("errors")):
            return None
        gdir = Path(b["dir"])
        errs, _man = cr.verify_release(gdir)
        record(f"verify generation rel-{stamp}", not errs, errs[:2])
        c = cr.cmd_certify(troot, gdir, stamp)
        record(f"certify rel-{stamp}", bool(c.get("ok")),
               f"eligible_records={c.get('eligible_records')}")
        bu = cr.cmd_bundle(troot, gdir, stamp)
        if not record(f"bundle rel-{stamp}", bu["ok"],
                      bu.get("errors")):
            return None
        bundle_path = troot / "evidence" / bu["bundle"]
        bundle = json.loads(bundle_path.read_text())
        return gdir, bundle_path, bundle

    # ---------- generation 1 ----------
    g1 = build_verify_certify_bundle("2026-12-03a")
    if not g1:
        sys.exit("generation-1 pipeline failed")
    gdir1, bundle1_path, bundle1 = g1
    ds1 = bundle1["dataset_sha256"]
    record("bundle contract spot-check", all(
        k in bundle1 for k in
        ("schema", "kind", "dataset_sha256", "payload_sha256",
         "record_eligibility", "activation", "admitted_records"))
        and bundle1["schema"] == "nepse-release-manifest/2"
        and bundle1["admitted_records"] == 0
        and bundle1["production_activation"] is False,
        f"dataset_sha256={ds1[:16]}… admitted_records=0")

    a1 = cr.cmd_activate(troot, out, "rel-2026-12-03a")
    record("activate generation rel-2026-12-03a", a1["ok"], a1.get("errors"))

    # ---------- assemble consumer payload dir ----------
    # generation files + certification payload share one root
    payload1 = workdir / "payload-gen1"
    if payload1.exists():
        shutil.rmtree(payload1)
    shutil.copytree(gdir1, payload1)
    cert_src = troot / "evidence" / \
        f"bundle_payload_{bundle1['bundle_id']}"
    shutil.copytree(cert_src / "certification",
                    payload1 / "certification")

    db = workdir / "rehearsal.duckdb"
    r = run_consumer("--manifest", bundle1_path,
                     "--payload-dir", payload1,
                     "--import-db", db,
                     "--expected-digest", ds1)
    record("consumer typed import gen1", r.returncode == 0,
           (r.stdout + r.stderr).strip().splitlines()[-1:])

    r = run_consumer("--manifest", bundle1_path,
                     "--payload-dir", payload1,
                     "--verify-db", db)
    record("consumer verify-db gen1", r.returncode == 0
           and "VERIFY-OK" in r.stdout, r.stdout.strip()[:120])

    # SQL readback through the consumer-created views
    con = None
    try:
        import duckdb
        con = duckdb.connect(str(db), read_only=True)
        views = [r_[0] for r_ in con.execute(
            "SELECT view_name FROM duckdb_views() WHERE "
            "view_name LIKE 'ohlcv%'").fetchall()]
        n = con.execute(
            f'SELECT count(*) FROM "{views[0]}"').fetchone()[0] \
            if views else 0
        val = con.execute(
            f'SELECT close FROM "{views[0]}" WHERE symbol=\'REH\' '
            "ORDER BY trade_date LIMIT 1").fetchone() if views else None
        record("database readback via generation views",
               n == 2 and val is not None,
               f"view={views[0] if views else None} rows={n} "
               f"first_close={val[0] if val else None}")
    except Exception as e:
        record("database readback via generation views", False, str(e))
    finally:
        if con is not None:
            con.close()

    # API readback: boot the real FastAPI app against the imported DB
    api_ok = False
    api_detail = ""
    try:
        env = dict(os.environ)
        env["NEPSE_API_DATABASE"] = str(db)
        env["NEPSE_DEPLOYMENT_MODE"] = ""
        api_log = open(workdir / "uvicorn.log", "w")
        proc = subprocess.Popen(
            [PY, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
             "--port", "18777"],
            cwd=str(REPO / "backend"), env=env,
            stdout=api_log, stderr=subprocess.STDOUT)
        import time
        import urllib.request
        deadline = time.time() + 90
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(
                        "http://127.0.0.1:18777/health", timeout=2) as resp:
                    if resp.status == 200:
                        api_ok = True
                        break
            except Exception:
                time.sleep(1)
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        api_log.close()
        if api_ok:
            api_detail = "/health 200 on imported research DB"
        else:
            api_detail = (workdir / "uvicorn.log").read_text()[-300:]
    except Exception as e:
        api_detail = f"app boot failed: {e}"
    record("API readback (app boots on imported DB, /health 200)",
           api_ok, api_detail)

    # PWA rendering: serve the real frontend statically, fetch shell assets
    pwa_ok, pwa_detail = False, ""
    try:
        proc = subprocess.Popen(
            [PY, "-m", "http.server", "18778", "--bind", "127.0.0.1"],
            cwd=str(REPO / "frontend"),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        import time
        import urllib.request
        time.sleep(1)
        man = urllib.request.urlopen(
            "http://127.0.0.1:18778/manifest.webmanifest",
            timeout=5).status
        sw = urllib.request.urlopen(
            "http://127.0.0.1:18778/sw.js", timeout=5).status
        idx = urllib.request.urlopen(
            "http://127.0.0.1:18778/index.html", timeout=5).status
        pwa_ok = man == sw == idx == 200
        pwa_detail = f"manifest={man} sw={sw} index={idx} " \
                     "(rendering covered by browser-acceptance CI)"
        proc.terminate()
        proc.wait(timeout=10)
    except Exception as e:
        pwa_detail = str(e)
    record("PWA shell assets served", pwa_ok, pwa_detail)

    # ---------- generation 2 + consumer switch + rollback ----------
    g2 = build_verify_certify_bundle("2026-12-03b")
    if not g2:
        record("generation-2 pipeline", False, "build failed")
    else:
        gdir2, bundle2_path, bundle2 = g2
        ds2 = bundle2["dataset_sha256"]
        a2 = cr.cmd_activate(troot, out, "rel-2026-12-03b")
        record("activate generation rel-2026-12-03b", a2["ok"], a2.get("errors"))
        payload2 = workdir / "payload-gen2"
        if payload2.exists():
            shutil.rmtree(payload2)
        shutil.copytree(gdir2, payload2)
        shutil.copytree(
            troot / "evidence" /
            f"bundle_payload_{bundle2['bundle_id']}" / "certification",
            payload2 / "certification")
        r = run_consumer("--manifest", bundle2_path,
                         "--payload-dir", payload2,
                         "--import-db", db,
                         "--expected-digest", ds2)
        record("consumer typed import gen2 (switch)", r.returncode == 0,
               (r.stdout + r.stderr).strip().splitlines()[-1:])
        r = run_consumer("--manifest", bundle2_path,
                         "--payload-dir", payload2,
                         "--verify-db", db)
        record("verify-db gen2 active", r.returncode == 0
               and "VERIFY-OK" in r.stdout, "")
        r = run_consumer("--manifest", bundle2_path,
                         "--payload-dir", payload2,
                         "--import-db", db, "--rollback")
        record("consumer rollback to gen1", r.returncode == 0
               and "ROLLED BACK" in r.stdout, r.stdout.strip()[:120])
        r = run_consumer("--manifest", bundle1_path,
                         "--payload-dir", payload1,
                         "--verify-db", db)
        record("verify-db after rollback (gen1 active)",
               r.returncode == 0 and "VERIFY-OK" in r.stdout, "")

    # ---------- revocation: producer refuses new activation ----------
    (troot / "evidence/release_gate_revocations.json").write_text(
        json.dumps({"revocations": [{
            "approval_sha256": approval_sha,
            "reason": "synthetic revocation test",
            "revoked": True}]}))
    g3 = cr.cmd_build(troot, adm_path, out, "2026-12-03c")
    a3 = cr.cmd_activate(troot, out, "rel-2026-12-03c") if g3.get("ok") else \
        {"ok": False, "errors": g3.get("errors")}
    record("revocation blocks new activation", not a3["ok"],
           a3.get("errors"))
    (troot / "evidence/release_gate_revocations.json").unlink()

    # ---------- tamper: consumer verify-db must reject ----------
    try:
        import duckdb as _d
        c2 = _d.connect(str(db))
        tbl = c2.execute(
            "SELECT table_name FROM information_schema.tables WHERE "
            "table_name LIKE 'staging_%ohlcv%' LIMIT 1").fetchone()
        if tbl:
            c2.execute(f'UPDATE "{tbl[0]}" SET close = close + 1 '
                       "WHERE rowid = (SELECT min(rowid) FROM "
                       f'"{tbl[0]}")')
            c2.close()
            r = run_consumer("--manifest", bundle1_path,
                             "--payload-dir", payload1,
                             "--verify-db", db)
            record("tampered DB rejected by verify-db",
                   r.returncode != 0, (r.stderr or r.stdout)[:120])
        else:
            record("tampered DB rejected by verify-db", False,
                   "no staging table found")
    except Exception as e:
        record("tampered DB rejected by verify-db", False, str(e))

    # ---------- evidence ----------
    prod_head = subprocess.run(
        ["git", "-C", str(prod), "rev-parse", "HEAD"],
        capture_output=True, text=True).stdout.strip()
    evidence = {
        "kind": "agent9_release_rehearsal_evidence",
        "date_utc": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat(),
        "synthetic": True,
        "admitted_records": 0,
        "producer_root": str(prod),
        "producer_head": prod_head,
        "consumer_script": str(CONSUMER),
        "dataset_sha256_gen1": ds1,
        "dataset_sha256_gen2": (bundle2["dataset_sha256"]
                                if g2 else None),
        "approval_sha256": approval_sha,
        "workdir": str(workdir),
        "steps": RESULTS,
        "all_ok": all(s["ok"] for s in RESULTS),
    }
    ev_path = REPO / "deploy" / "staging" / "evidence" / \
        "agent9_release_rehearsal_synthetic.json"
    ev_path.write_text(json.dumps(evidence, indent=1) + "\n")
    print(f"\nevidence -> {ev_path}")
    print(f"ALL OK: {evidence['all_ok']} "
          f"({sum(1 for s in RESULTS if s['ok'])}/{len(RESULTS)} steps)")
    if not args.keep and not args.workdir:
        pass  # tempdir left in place for inspection; printed above
    sys.exit(0 if evidence["all_ok"] else 1)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Continuous synthetic authenticated release rehearsal — Level 2.

Exercises two separately verified synthetic paths across the producer and
consumer repositories: the typed release-bundle import into rehearsal.duckdb,
and a separate application API projection ingested from the same canonical
CSV source files. The app API does NOT read rehearsal.duckdb; this rehearsal
does not claim a hash-identical typed-import-to-API handoff:

  signed authorization (p166.v1 HMAC gate approval, synthetic key)
    -> record admission (frozen key set + admitted CA-clearance file)
    -> certification (actual cmd_certify logic; >=1 genuinely ELIGIBLE
       synthetic record via admitted clearance + sidecar-carried
       turnover — no manual eligibility override)
    -> immutable generation -> COMPLETE staging bundle covering the
       full supported contract (12 yearly canonical partitions +
       5 dataset partitions + held ledgers + certification = 20
       imported tables + manifest JSONs)
    -> typed DuckDB import (scripts/staging_release_refresh.py with
       --allow-eligible-records + bound gate evidence)
    -> verify-db + SQL readback
    -> separate app projection: canonical CSV -> /v1/ingest/csv
       -> /v1/data + /v1/scan -> backtesting_engine.run_strategy_horizons
    -> PWA shell
    -> second generation switch -> consumer rollback
    -> revocation (producer refuses re-activation) -> tamper rejection

Everything is synthetic: fixtures are generated in a temp dir, the
signing key is a throwaway rehearsal key, dataset admitted_records
stays 0 and no real owner approval is created or consumed. The single
certification-ELIGIBLE record is synthetic evidence admitted through
the actual certification logic; it remains research-only staging data
(production_activation=false, production recommendations disabled).

Usage:
  python3 scripts/release_rehearsal.py \
      --producer-root /path/to/Nepse-master-data \
      [--workdir DIR] [--keep] [--out evidence.json]

Requires: python3.11+, duckdb, fastapi/uvicorn (app legs).
"""
import argparse
import csv
import hashlib
import importlib.util
import json
import os
import shutil
import socket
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

# 12 synthetic trading dates -> 12 canonical ohlcv_YYYY partitions,
# matching the real bundle's yearly coverage shape.
TRADE_DATES = [f"{y}-01-05" for y in range(2015, 2027)]
ELIGIBLE_DATE = "2015-01-05"   # the single CA-cleared record
LATEST_SESSION = "2026-12-31"


def _free_loopback_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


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


def http_json(url, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--producer-root", required=True,
                    help="Nepse-master-data checkout containing tools/")
    ap.add_argument("--workdir", default=None)
    ap.add_argument("--keep", action="store_true",
                    help="keep the synthetic workdir")
    ap.add_argument("--out", default=None,
                    help="evidence JSON output path")
    args = ap.parse_args()

    prod = Path(args.producer_root).resolve()
    tools = prod / "tools"
    for needed in ("canonical_release.py",
                   "p154_capture_attestation.py"):
        if not (tools / needed).is_file():
            sys.exit(f"producer tool missing: {tools/needed}")

    workdir = Path(args.workdir) if args.workdir else Path(
        tempfile.mkdtemp(prefix="agent9-rehearsal-l2-"))
    workdir.mkdir(parents=True, exist_ok=True)
    print(f"rehearsal workdir: {workdir}")

    sys.path.insert(0, str(tools))
    cr = load_module("canonical_release", tools / "canonical_release.py")
    p154 = load_module("p154_capture_attestation",
                       tools / "p154_capture_attestation.py")

    # ================= synthetic producer root =================
    troot = workdir / "producer"
    for d in ("evidence", "calendar", "security_master", "releases",
              "verified/floorsheet", "verified/market_sentiment",
              "verified/sector", "verified/corporate_actions"):
        (troot / d).mkdir(parents=True, exist_ok=True)

    cal_dates = TRADE_DATES + [LATEST_SESSION]
    with open(troot / "calendar/trading_calendar.csv", "w",
              newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "status"])
        for d in cal_dates:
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

    # ---- staged source payloads (hash-verified provenance bytes) ----
    src = workdir / "src_payloads"
    src.mkdir(exist_ok=True)
    cols = ["d", "o", "h", "l", "c", "ltp", "vwap", "vol", "to", "dp"]
    # deterministic per-date OHLCV; "to" (turnover) present on every row
    # so the eligible record's turnover dimension verifies via the
    # authenticated sidecar path.
    src_rows = []
    for i, d in enumerate(TRADE_DATES):
        base = 100 + i
        src_rows.append([d, base, base + 1, base - 1, base + 0.5,
                         base + 0.5, base + 0.4, 1000 + i,
                         (1000 + i) * (base + 0.5), 0.5])
    payload = {"symbol": "REH", "cols": cols, "rows": src_rows}
    (src / "REH.json").write_text(json.dumps(payload))
    prov_sha = sha256_file(src / "REH.json")

    # synthetic CA-clearance evidence payload — its sha256 is the
    # evidence_ref inside the admitted clearance file.
    ca_doc = {"kind": "ca_clearance_source_evidence", "symbol": "REH",
              "note": "synthetic corporate-action clearance evidence; "
                      "no real CA event implied"}
    (src / "ca_evidence_REH.json").write_text(json.dumps(ca_doc))
    ca_ev_sha = sha256_file(src / "ca_evidence_REH.json")

    # ---- admission candidates: 12 admitted raw rows (one per year),
    #      1 admitted bad-geometry row (held), 1 admitted duplicate key
    #      (held + duplicate ledger), 1 non-admitted adj row ---------
    cand_path = troot / "evidence/admission_candidates_reh.csv"
    cand_rows = []
    for i, d in enumerate(TRADE_DATES):
        r = src_rows[i]
        cand_rows.append(["reh", "1", "REH", d, "raw",
                          r[1], r[2], r[3], r[4], r[7],
                          "reh_src", str(i + 1),
                          f"{prov_sha}:REH.json",
                          "2026-11-29T00:00:00+00:00",
                          f"{d}T00:00:00+00:00"])
    # bad geometry admitted row -> held_records (high < low)
    cand_rows.append(["reh", "1", "REH", "2026-01-06", "raw",
                      50, 40, 60, 55, 500, "reh_src", "99",
                      f"{prov_sha}:REH.json",
                      "2026-11-29T00:00:00+00:00",
                      "2026-01-06T00:00:00+00:00"])
    # duplicate admitted key (same sid/date/basis as 2015 row, different
    # values, second candidate file) -> duplicate_admitted_key held
    dup_path = troot / "evidence/admission_candidates_reh_dup.csv"
    with open(cand_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["candidate_set", "security_id", "symbol",
                    "trade_date", "price_basis", "open", "high",
                    "low", "close", "volume", "source_id",
                    "source_record", "provenance_ref",
                    "captured_at", "available_at"])
        w.writerows(cand_rows)
        # non-admitted adjusted-basis row on a DIFFERENT date — an adj
        # candidate sharing (sid, trade_date) with the eligible raw row
        # would poison the basis-conflict set and correctly block it.
        w.writerow(["reh", "1", "REH", "2016-01-05", "adj", "100",
                    "101", "99", "100.5", "800", "reh_src", "3",
                    "", "", ""])
    with open(dup_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["candidate_set", "security_id", "symbol",
                    "trade_date", "price_basis", "open", "high",
                    "low", "close", "volume", "source_id",
                    "source_record", "provenance_ref",
                    "captured_at", "available_at"])
        w.writerow(["reh2", "1", "REH", ELIGIBLE_DATE, "raw",
                    999, 1001, 998, 1000, 700, "reh_src", "77",
                    f"{prov_sha}:REH.json",
                    "2026-11-29T00:00:00+00:00",
                    f"{ELIGIBLE_DATE}T00:00:00+00:00"])

    # ---- tier assignments + tiers report + gate request -------------
    asg = troot / "evidence/admission_tier_assignments_reh.csv"
    with open(asg, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["candidate_set", "symbol", "trade_date",
                    "security_id", "price_basis", "tier", "reasons"])
        for d in TRADE_DATES + ["2026-01-06"]:
            w.writerow(["reh", "REH", d, "1", "raw",
                        "A_VERIFIED_PENDING_RELEASE", "x"])
        w.writerow(["reh", "REH", "2016-01-05", "1", "adj",
                    "D_QUARANTINED", "x"])
        w.writerow(["reh2", "REH", ELIGIBLE_DATE, "1", "raw",
                    "A_VERIFIED_PENDING_RELEASE", "x"])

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

    n_assign = len(TRADE_DATES) + 2
    tiers = {"report": {"reviewed": n_assign + 1,
                        "tiers": {"A": n_assign, "D": 1},
                        "admitted": 0}}
    tp = troot / "evidence/exception_admission_tiers_reh.json"
    tp.write_text(json.dumps(tiers))
    req = {"schema_version": 1, "kind": "release_gate_request",
           "tier_report": "exception_admission_tiers_reh.json",
           "tier_report_sha256": sha256_file(tp),
           "tier_assignments": [
               {"name": asg.name, "sha256": sha256_file(asg)}]}
    (troot / "evidence/release_gate_request_reh.json"
     ).write_text(json.dumps(req))

    # ---- verified/ dataset producer sources (5 partitions; broker
    #      aggregates intentionally absent -> BLOCKED, matching the
    #      real bundle) ----------------------------------------------
    def wcsv(rel, header, rows):
        p = troot / "verified" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)

    wcsv("floorsheet/bulk_transactions.csv",
         ["trade_date", "symbol", "quantity", "rate"],
         [[d, "REH", 10 + i, 100 + i]
          for i, d in enumerate(TRADE_DATES[:4])])
    wcsv("market_sentiment/market_summary_daily.csv",
         ["date", "index_close", "advancers", "decliners"],
         [[d, 1000 + i, 50, 40] for i, d in enumerate(TRADE_DATES)])
    wcsv("sector/sector_data_daily.csv",
         ["date", "sector", "index_close", "turnover"],
         [[d, "BANK", 500 + i, 1000] for i, d in enumerate(TRADE_DATES)])
    wcsv("sector/sector_history.csv",
         ["date", "sector", "index_close"],
         [[d, "BANK", 500 + i] for i, d in enumerate(TRADE_DATES)])
    wcsv("corporate_actions/corporate_actions.csv",
         ["event_date", "symbol", "action_type", "ratio"],
         [["2016-01-05", "REH", "dividend", "0.5"]])

    # ---- corporate-action clearance evidence (nepse-ca-clearance/1) --
    # Agent 8's certified contract: per-security clearance whose
    # payload_sha256 must resolve to hash-verified staged source bytes.
    # Window covers ONLY 2015 -> exactly one record becomes eligible;
    # the other 11 stay ca_clearance=UNVERIFIED (honest negatives).
    clearance = troot / "evidence/corporate_action_clearance.json"
    clearance.write_text(json.dumps({
        "kind": "corporate_action_clearance",
        "schema_version": 1,
        "securities": {"1": {
            "effective_from": "2015-01-01",
            "effective_to": "2015-12-31",
            "ex_dates": [],
            "payload_sha256": ca_ev_sha}}}))

    # ---- synthetic operator keyring + signed authorization ----------
    keydir = workdir / "keys"
    keydir.mkdir(exist_ok=True)
    syn_key = bytes.fromhex("42" * 32)
    syn_kid = p154.key_id(syn_key)
    keyring = keydir / "keyring.json"
    keyring.write_text(json.dumps({"keys": [
        {"key_id": syn_kid, "key_hex": syn_key.hex()}]}))
    os.environ["NEPSE_OPERATOR_KEYRING"] = str(keyring)
    os.environ["NEPSE_CERT_SOURCE_DIRS"] = str(src)

    payload_ap = {"decision": "APPROVED",
                  "request_sha256": req["tier_report_sha256"],
                  "methodology_version": "release_gate.v1",
                  "reviewer": "SYNTHETIC_REHEARSAL",
                  "decided_at": "2026-12-03T00:00:00+00:00",
                  "rationale": "synthetic rehearsal — not an owner approval"}
    appr = {"kind": "release_gate_approval",
            "attestation": {
                "attestation_version": "p166.v1",
                "signer_key_id": syn_kid,
                "payload": payload_ap,
                "signature": p154.sign(payload_ap, syn_key)}}
    appr_path = troot / "evidence/release_gate_approval.json"
    appr_path.write_text(json.dumps(appr))
    approval_sha = sha256_file(appr_path)
    record("signed authorization (p166.v1 HMAC, synthetic key)", True,
           f"key_id={syn_kid[:16]}… approval_sha256={approval_sha[:16]}…")

    # admission artifact MUST use the producer's fixed gate filename so
    # cmd_certify's admission_authenticated check binds it.
    adm_keys = [["1", d, "raw"] for d in TRADE_DATES + ["2026-01-06"]]
    adm = {"schema_version": 1, "kind": "release_admission",
           "request": "release_gate_request_reh.json",
           "tier_report": "exception_admission_tiers_reh.json",
           "tier_report_sha256": req["tier_report_sha256"],
           "approval_sha256": approval_sha,
           "admitted": len(adm_keys),
           "keys": adm_keys}
    adm_path = troot / "evidence/release_admission_2026-11-29.json"
    adm_path.write_text(json.dumps(adm))
    record("record admission artifact (frozen keys)", True,
           f"admitted_keys={len(adm_keys)} "
           "dataset_admitted_records=0")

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
               f"eligible_records={c.get('eligible_records')} "
               f"records={c.get('records')}")
        bu = cr.cmd_bundle(troot, gdir, stamp)
        if not record(f"bundle rel-{stamp}", bu["ok"],
                      bu.get("errors")):
            return None
        bundle_path = troot / "evidence" / bu["bundle"]
        bundle = json.loads(bundle_path.read_text())
        return gdir, bundle_path, bundle

    def assemble_payload(gdir, bundle):
        payload_dir = workdir / f"payload-{bundle['bundle_id']}"
        if payload_dir.exists():
            shutil.rmtree(payload_dir)
        shutil.copytree(gdir, payload_dir)
        cert_src = troot / "evidence" / \
            f"bundle_payload_{bundle['bundle_id']}"
        shutil.copytree(cert_src / "certification",
                        payload_dir / "certification")
        return payload_dir

    def gate_evidence(bundle):
        ev = workdir / f"gate_evidence_{bundle['bundle_id']}.json"
        ev.write_text(json.dumps({
            "bundle_id": bundle["bundle_id"],
            "dataset_sha256": bundle["dataset_sha256"],
            "release_id": bundle["release_id"],
            "approval": {"decision": "APPROVED",
                         "synthetic_rehearsal": True,
                         "approval_sha256": approval_sha}}))
        return ev

    def consumer_args(bundle, payload_dir, *extra):
        """Full authenticated consumer argv for an eligible bundle —
        every operation (import/verify/rollback) needs the opt-in +
        bound gate evidence."""
        return ["--manifest", bundle[0], "--payload-dir", payload_dir,
                "--allow-eligible-records",
                "--release-gate-evidence", bundle[1], *extra]

    # ---------- generation 1 ----------
    g1 = build_verify_certify_bundle("2026-12-03a")
    if not g1:
        sys.exit("generation-1 pipeline failed")
    gdir1, bundle1_path, bundle1 = g1
    ds1 = bundle1["dataset_sha256"]
    elig1 = bundle1["record_eligibility"].get("eligible_records", 0)
    nfiles1 = len(bundle1["files"])
    ncsv1 = sum(1 for f in bundle1["files"] if f["path"].endswith(".csv"))
    record("bundle contract spot-check", all(
        k in bundle1 for k in
        ("schema", "kind", "dataset_sha256", "payload_sha256",
         "record_eligibility", "activation", "admitted_records"))
        and bundle1["schema"] == "nepse-release-manifest/2"
        and bundle1["admitted_records"] == 0
        and bundle1["production_activation"] is False,
        f"dataset_sha256={ds1[:16]}… files={nfiles1} csv_tables={ncsv1} "
        f"eligible_records={elig1}")
    sidecar = [f["path"] for f in bundle1["files"]
               if "turnover" in f["path"]]
    record("full contract + eligible record + turnover sidecar",
           ncsv1 >= 20 and elig1 >= 1 and sidecar,
           f"csv_tables={ncsv1} eligible_records={elig1} "
           f"sidecar={sidecar} "
           f"states={bundle1.get('dataset_admission_states')}")

    a1 = cr.cmd_activate(troot, out, "rel-2026-12-03a")
    record("activate generation rel-2026-12-03a", a1["ok"], a1.get("errors"))

    payload1 = assemble_payload(gdir1, bundle1)
    db = workdir / "rehearsal.duckdb"
    ev1 = gate_evidence(bundle1)
    r = run_consumer("--manifest", bundle1_path,
                     "--payload-dir", payload1,
                     "--import-db", db,
                     "--expected-digest", ds1,
                     "--allow-eligible-records",
                     "--release-gate-evidence", ev1)
    record(f"consumer typed import gen1 ({ncsv1} CSV tables, eligible=1)",
           r.returncode == 0,
           (r.stdout + r.stderr).strip().splitlines()[-1:])

    # negative control: same bundle WITHOUT the eligible flag must fail
    db_neg = workdir / "rehearsal-neg.duckdb"
    rneg = run_consumer("--manifest", bundle1_path,
                        "--payload-dir", payload1,
                        "--import-db", db_neg,
                        "--expected-digest", ds1)
    record("eligible bundle rejected without opt-in flag",
           rneg.returncode != 0, (rneg.stderr or rneg.stdout)[:120])

    r = run_consumer("--manifest", bundle1_path,
                     "--payload-dir", payload1,
                     "--verify-db", db,
                     "--allow-eligible-records",
                     "--release-gate-evidence", ev1)
    record("consumer verify-db gen1", r.returncode == 0
           and "VERIFY-OK" in r.stdout, r.stdout.strip()[:140])

    # SQL readback: count imported views + find the ELIGIBLE ledger row
    con = None
    try:
        import duckdb
        con = duckdb.connect(str(db), read_only=True)
        views = {x[0] for x in con.execute(
            "SELECT view_name FROM duckdb_views()").fetchall()}
        # expected view per CSV payload file (consumer names views by
        # sanitized CSV stem)
        import re as _re
        expected = set()
        for f in bundle1["files"]:
            if f["path"].endswith(".csv"):
                stem = _re.sub(r"[^A-Za-z0-9_]", "_",
                               Path(f["path"]).stem)
                expected.add(_re.sub(r"^\d", "_", stem))
        missing_views = expected - views
        nrows = 0
        for v in expected & views:
            try:
                nrows += con.execute(f'SELECT count(*) FROM "{v}"'
                                     ).fetchone()[0]
            except Exception:
                pass
        # certification ledger view -> the ELIGIBLE synthetic record
        led = [v for v in expected & views
               if "certification" in v and "summary" not in v]
        elig_row = None
        if led:
            elig_row = con.execute(
                f'SELECT symbol, trade_date, eligible FROM "{led[0]}" '
                "WHERE eligible='ELIGIBLE'").fetchall()
        record("database readback via generation views",
               not missing_views and elig_row,
               f"expected_views={len(expected)} missing={sorted(missing_views)[:3]} "
               f"total_rows={nrows} eligible_rows={elig_row}")
    except Exception as e:
        record("database readback via generation views", False, str(e))
    finally:
        if con is not None:
            con.close()

    # ---------- application legs: ingest -> data API -> scanner ->
    #            backtesting engine -> PWA --------------------------
    app_db = workdir / "app.duckdb"
    app_env = dict(os.environ)
    app_env["NEPSE_API_DATABASE"] = str(app_db)
    app_env["NEPSE_DEPLOYMENT_MODE"] = ""
    api_port = _free_loopback_port()
    api_base = f"http://127.0.0.1:{api_port}"
    api_log = open(workdir / "uvicorn.log", "w")
    proc = subprocess.Popen(
        [PY, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
         "--port", str(api_port)],
        cwd=str(REPO / "backend"), env=app_env,
        stdout=api_log, stderr=subprocess.STDOUT)
    api_ok = False
    try:
        deadline = time.time() + 90
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            try:
                with urllib.request.urlopen(api_base + "/health", timeout=2) as resp:
                    if resp.status == 200 and proc.poll() is None:
                        api_ok = True
                        break
            except Exception:
                time.sleep(1)
    finally:
        pass
    record("separate app projection API process health", api_ok,
           "/health 200" if api_ok else
           (workdir / "uvicorn.log").read_text()[-300:])

    if api_ok:
        # ingest the hash-verified canonical OHLCV into the app store
        # through the REAL /v1/ingest/csv endpoint (app CSV format)
        import io
        app_csv = "symbol,date,open,high,low,close,volume\n"
        canon_rows = []
        for canon in sorted((gdir1 / "canonical").glob("ohlcv_*.csv")):
            with open(canon, newline="") as f:
                for row in csv.DictReader(f):
                    app_csv += (f"{row['symbol']},{row['trade_date']},"
                                f"{row['open']},{row['high']},{row['low']},"
                                f"{row['close']},{row['volume']}\n")
                    canon_rows.append(row)
        boundary = "----agent9boundary"
        body = (f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="file"; '
                f'filename="canon.csv"\r\n'
                f"Content-Type: text/csv\r\n\r\n{app_csv}\r\n"
                f"--{boundary}--\r\n").encode()
        req = urllib.request.Request(
            api_base + "/v1/ingest/csv", data=body,
            headers={"Content-Type":
                     f"multipart/form-data; boundary={boundary}"})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                ing = json.loads(resp.read().decode())
            record("app ingest via /v1/ingest/csv",
                   resp.status == 200
                   and ing.get("rows_accepted", 0) == len(canon_rows),
                   f"rows_accepted={ing.get('rows_accepted')} "
                   f"expected={len(canon_rows)}")
        except Exception as e:
            record("app ingest via /v1/ingest/csv", False, str(e))
            ing = {}

        # data-bearing API responses (not just health checks)
        try:
            st, dat = http_json(api_base + "/v1/data/REH")
            record("GET /v1/data/REH returns ingested bars",
                   st == 200 and len(dat.get("rows", [])) == len(canon_rows),
                   f"status={st} rows={len(dat.get('rows', []))} "
                   f"expected={len(canon_rows)}")
        except Exception as e:
            record("GET /v1/data/REH returns ingested bars", False, str(e))
        try:
            body = json.dumps({"symbols": ["REH"]}).encode()
            req = urllib.request.Request(
                api_base + "/v1/scan", data=body,
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                scan = json.loads(resp.read().decode())
            res = (scan.get("results") or [{}])[0]
            record("POST /v1/scan executes (honest scope result)",
                   resp.status == 200 and "status" in res,
                   f"status={res.get('status')} "
                   f"bucket={res.get('result_bucket')}")
        except Exception as e:
            record("POST /v1/scan executes (honest scope result)",
                   False, str(e))

        # backtesting engine: actual consumer on the same bars —
        # four horizons x partitions, honest zero-trade result expected
        # on 1 bar of history (no fabricated trades).
        try:
            sys.path.insert(0, str(REPO / "backend"))
            from app import backtesting_engine as be
            bars = {"REH": [
                {"date": r["trade_date"], "open": float(r["open"]),
                 "high": float(r["high"]), "low": float(r["low"]),
                 "close": float(r["close"]),
                 "volume": int(r["volume"])}
                for r in canon_rows]}
            bt = be.run_strategy_horizons(
                strategy_id="trend_momentum",
                signals=[], bars_by_symbol=bars,
                partitions=["out_of_sample"])
            hr = bt.get("horizon_results", [])
            record("backtesting_engine.run_strategy_horizons executes",
                   len(hr) == 4 and bt.get("admitted_records") == 0,
                   f"horizons={len(hr)} admitted_records=0 "
                   f"cost_basis={hr[0].get('cost_basis') if hr else None}")
        except Exception as e:
            record("backtesting_engine.run_strategy_horizons executes",
                   False, str(e))
    else:
        record("app ingest/data/scan/backtest legs", False,
               "API did not start")
    try:
        proc.terminate()
        proc.wait(timeout=10)
    except Exception:
        proc.kill()
    api_log.close()

    # PWA rendering: serve the real frontend statically
    pwa_ok, pwa_detail = False, ""
    pwa_port = _free_loopback_port()
    pwa_base = f"http://127.0.0.1:{pwa_port}"
    proc = subprocess.Popen(
        [PY, "-m", "http.server", str(pwa_port), "--bind", "127.0.0.1"],
        cwd=str(REPO / "frontend"),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(0.2)
        if proc.poll() is not None:
            raise RuntimeError("PWA static server exited before probes")
        man = urllib.request.urlopen(
            pwa_base + "/manifest.webmanifest", timeout=5).status
        sw = urllib.request.urlopen(pwa_base + "/sw.js", timeout=5).status
        idx = urllib.request.urlopen(pwa_base + "/index.html", timeout=5).status
        pwa_ok = man == sw == idx == 200 and proc.poll() is None
        pwa_detail = f"pid_alive={proc.poll() is None} port={pwa_port} manifest={man} sw={sw} index={idx}"
    except Exception as e:
        pwa_detail = str(e)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    record("PWA shell assets served", pwa_ok, pwa_detail)

    # ---------- generation 2 + consumer switch + rollback ----------
    g2 = build_verify_certify_bundle("2026-12-03b")
    if not g2:
        record("generation-2 pipeline", False, "build failed")
    else:
        gdir2, bundle2_path, bundle2 = g2
        ds2 = bundle2["dataset_sha256"]
        elig2 = bundle2["record_eligibility"].get("eligible_records", 0)
        a2 = cr.cmd_activate(troot, out, "rel-2026-12-03b")
        record("activate generation rel-2026-12-03b", a2["ok"],
               a2.get("errors"))
        payload2 = assemble_payload(gdir2, bundle2)
        ev2 = gate_evidence(bundle2)
        r = run_consumer("--manifest", bundle2_path,
                         "--payload-dir", payload2,
                         "--import-db", db,
                         "--expected-digest", ds2,
                         "--allow-eligible-records",
                         "--release-gate-evidence", ev2)
        record("consumer typed import gen2 (switch)", r.returncode == 0,
               (r.stdout + r.stderr).strip().splitlines()[-1:])
        r = run_consumer("--manifest", bundle2_path,
                         "--payload-dir", payload2,
                         "--verify-db", db,
                         "--allow-eligible-records",
                         "--release-gate-evidence", ev2)
        record("verify-db gen2 active", r.returncode == 0
               and "VERIFY-OK" in r.stdout, "")
        r = run_consumer("--manifest", bundle2_path,
                         "--payload-dir", payload2,
                         "--import-db", db, "--rollback",
                         "--allow-eligible-records",
                         "--release-gate-evidence", ev2)
        record("consumer rollback to gen1", r.returncode == 0
               and "ROLLED BACK" in r.stdout, r.stdout.strip()[:120])
        r = run_consumer("--manifest", bundle1_path,
                         "--payload-dir", payload1,
                         "--verify-db", db,
                         "--allow-eligible-records",
                         "--release-gate-evidence", ev1)
        record("verify-db after rollback (gen1 active)",
               r.returncode == 0 and "VERIFY-OK" in r.stdout, "")
        record("gen2 eligibility parity", elig2 == elig1,
               f"gen1={elig1} gen2={elig2}")

    # ---------- revocation: producer refuses new activation ----------
    (troot / "evidence/release_gate_revocations.json").write_text(
        json.dumps({"revocations": [{
            "approval_sha256": approval_sha,
            "reason": "synthetic revocation test",
            "revoked": True}]}))
    g3 = cr.cmd_build(troot, adm_path, out, "2026-12-03c")
    a3 = cr.cmd_activate(troot, out, "rel-2026-12-03c") if g3.get("ok") \
        else {"ok": False, "errors": g3.get("errors")}
    rejection_detail = a3.get("errors") or g3.get("errors") or []
    revocation_specific = (not a3.get("ok")
                           and "revok" in str(rejection_detail).lower())
    record("revocation blocks new activation", revocation_specific,
           {"build_errors": g3.get("errors"),
            "activation_errors": a3.get("errors")})
    (troot / "evidence/release_gate_revocations.json").unlink()

    # ---------- tamper: consumer verify-db must reject --------------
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
                             "--verify-db", db,
                             "--allow-eligible-records",
                             "--release-gate-evidence", ev1)
            record("tampered DB rejected by verify-db",
                   r.returncode != 0 and "tampering" in (r.stderr + r.stdout),
                   (r.stderr or r.stdout)[:120])
        else:
            record("tampered DB rejected by verify-db", False,
                   "no staging table found")
    except Exception as e:
        record("tampered DB rejected by verify-db", False, str(e))

    # ---------- evidence ----------
    prod_head = subprocess.run(
        ["git", "-C", str(prod), "rev-parse", "HEAD"],
        capture_output=True, text=True).stdout.strip()
    prod_ref_result = subprocess.run(
        ["git", "-C", str(prod), "symbolic-ref", "--quiet", "--short", "HEAD"],
        capture_output=True, text=True)
    prod_ref = prod_ref_result.stdout.strip() if prod_ref_result.returncode == 0 else None
    evidence = {
        "kind": "agent9_release_rehearsal_l2_evidence",
        "date_utc": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat(),
        "synthetic": True,
        "admitted_records": 0,
        "producer_root": str(prod),
        "producer_branch": prod_ref,
        "producer_ref": prod_ref or "DETACHED",
        "producer_head": prod_head,
        "application_projection_is_separate_from_typed_import": True,
        "direct_typed_import_api_readback": "not_wired_not_claimed",
        "consumer_script": str(CONSUMER),
        "consumer_head": subprocess.run(
            ["git", "-C", str(REPO), "rev-parse", "HEAD"],
            capture_output=True, text=True).stdout.strip(),
        "dataset_sha256_gen1": ds1,
        "dataset_sha256_gen2": (bundle2["dataset_sha256"] if g2 else None),
        "eligible_records_gen1": elig1,
        "eligible_records_gen2": (elig2 if g2 else None),
        "files_gen1": nfiles1, "csv_tables_gen1": ncsv1,
        "approval_sha256": approval_sha,
        "workdir": str(workdir),
        "steps": RESULTS,
        "all_ok": all(s["ok"] for s in RESULTS),
    }
    out_path = Path(args.out) if args.out else \
        REPO / "deploy" / "staging" / "evidence" / \
        "agent9_release_rehearsal_l2_synthetic.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(evidence, indent=1) + "\n")
    print(f"evidence -> {out_path}")
    print(f"RESULT: {'ALL PASS' if evidence['all_ok'] else 'FAILURES'} "
          f"({sum(1 for s in RESULTS if s['ok'])}/{len(RESULTS)})")
    if not args.keep and not args.workdir:
        shutil.rmtree(workdir, ignore_errors=True)
    sys.exit(0 if evidence["all_ok"] else 1)


if __name__ == "__main__":
    main()

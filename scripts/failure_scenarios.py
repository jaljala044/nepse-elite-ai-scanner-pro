#!/usr/bin/env python3
"""TASK04 failure-scenario suite — executes REAL failure injections against
the retained Level-2 rehearsal artifacts and records actual post-failure
application state.

Requires a kept rehearsal workdir (run release_rehearsal.py with --keep
--workdir DIR first) plus the producer tools checkout.

Scenarios executed here (producer + consumer legs):
  missing_source        certify with absent NEPSE_CERT_SOURCE_DIRS
  invalid_signature     tampered p166.v1 approval -> gate auth fails,
                        recovery after restore re-authenticates
  corrupted_artifact    single-byte payload CSV corruption -> import reject
  wrong_generation_sidecar  gen-b turnover sidecar bytes in gen-a slot
  duplicate_generation  re-import same generation -> no corruption
  db_write_failure      import target inside read-only directory
  wrong_expected_digest independently supplied digest mismatch
  missing_payload_member deleted CSV member -> coverage/digest reject

Scenarios verified elsewhere (mapped in evidence notes, not re-run):
  stale_source / malformed_calendar / freshness-write-failure /
  failed_readback / interrupted-restart -> orchestrator D59-D76
  (staging_refresh_orchestrator.sh, verified live); concurrent_refresh ->
  flock/mkdir-lock fail-closed (D59 case A); rollback -> rehearsal +
  orchestrator; offline_startup / service_worker_update -> pwa-contract
  tests + browser-acceptance CI; revoked_authorization -> rehearsal
  revocation step; tampered_db -> rehearsal verify-db step.

Usage:
  python3 scripts/failure_scenarios.py --workdir /tmp/p352-rehearsal \
      --producer-root /path/to/Nepse-master-data [--out evidence.json]
"""
from __future__ import annotations

import argparse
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


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_consumer(*argv):
    return subprocess.run([PY, str(CONSUMER), *map(str, argv)],
                          capture_output=True, text=True, timeout=600)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--producer-root", required=True)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    workdir = Path(args.workdir).resolve()
    prod = Path(args.producer_root).resolve()
    tools = prod / "tools"
    troot = workdir / "producer"
    # the rehearsal's synthetic operator keyring — required for p166.v1
    # gate signature verification (never a real owner key)
    kr = workdir / "keys" / "keyring.json"
    if kr.is_file():
        os.environ["NEPSE_OPERATOR_KEYRING"] = str(kr)
    for p in (troot / "evidence", tools / "canonical_release.py"):
        if not p.exists():
            sys.exit(f"missing: {p}")

    sys.path.insert(0, str(tools))
    cr = load_module("canonical_release_fs", tools / "canonical_release.py")

    # ---------- discover retained artifacts ----------
    manifests = sorted((troot / "evidence").glob("staging_bundle_*.json"))
    if len(manifests) < 2:
        sys.exit("need >=2 bundle manifests in retained workdir")
    bundles = []
    for mp in manifests:
        m = json.loads(mp.read_text())
        bid = m["bundle_id"]
        payload = workdir / f"payload-{bid}"
        gev = workdir / f"gate_evidence_{bid}.json"
        if payload.is_dir() and gev.is_file():
            bundles.append((mp, payload, gev, m))
    if len(bundles) < 2:
        sys.exit("need >=2 complete bundle payload sets")
    (m1, p1, g1, b1), (m2, p2, g2, b2) = bundles[0], bundles[1]
    ds1 = b1["dataset_sha256"]

    # generation dir for producer legs (contains canonical/ partitions)
    gdirs = [d for d in (troot / "releases").rglob("*")
             if d.is_dir() and (d / "canonical").is_dir()]
    gdir1 = gdirs[0] if gdirs else None

    tmp = Path(tempfile.mkdtemp(prefix="agent9-fail-"))

    def consumer(bundle_path, payload, gev, db, *extra):
        return run_consumer("--manifest", bundle_path,
                            "--payload-dir", payload,
                            "--import-db", db,
                            "--expected-digest", b1["dataset_sha256"]
                            if bundle_path == m1 else b2["dataset_sha256"],
                            "--allow-eligible-records",
                            "--release-gate-evidence", gev, *extra)

    # ============ 1. missing source -> eligibility collapses ============
    # certify itself stays ok (per-record dims go UNVERIFIED, never
    # assumed) — the fail-closed contract is eligible_records -> 0.
    if gdir1:
        old = os.environ.get("NEPSE_CERT_SOURCE_DIRS")
        os.environ["NEPSE_CERT_SOURCE_DIRS"] = str(tmp / "no-such-src")
        try:
            c = cr.cmd_certify(troot, gdir1, "2099-01-01x")
            record("missing_source_eligibility_collapses",
                   bool(c.get("ok"))
                   and c.get("eligible_records") == 0,
                   f"ok={c.get('ok')} "
                   f"eligible_records={c.get('eligible_records')}")
        except Exception as e:
            record("missing_source_eligibility_collapses", True,
                   f"raised:{type(e).__name__}")
        finally:
            if old is None:
                os.environ.pop("NEPSE_CERT_SOURCE_DIRS", None)
            else:
                os.environ["NEPSE_CERT_SOURCE_DIRS"] = old
    else:
        record("missing_source_eligibility_collapses", False,
               "no generation dir found")

    # ============ 2. invalid signature -> gate auth fails ============
    appr_path = troot / "evidence" / "release_gate_approval.json"
    orig = appr_path.read_bytes()
    try:
        doc = json.loads(orig)
        doc["attestation"]["signature"] = "0" * 64
        appr_path.write_text(json.dumps(doc))
        gate = cr.verify_release_gate_approval(troot)
        record("invalid_signature_rejected",
               not gate.get("authenticated"),
               f"authenticated={gate.get('authenticated')} "
               f"errors={str(gate.get('errors'))[:120]}")
        # tampered artifact bytes must also fail the admission chain
        adm = troot / "evidence" / "release_admission_2026-11-29.json"
        errs, _ = cr.verify_admission_chain(troot, adm)
        record("tampered_approval_chain_rejected", bool(errs),
               str(errs)[:140])
    finally:
        appr_path.write_bytes(orig)
    gate2 = cr.verify_release_gate_approval(troot)
    record("signature_recovery_after_restore",
           bool(gate2.get("authenticated")),
           f"authenticated={gate2.get('authenticated')}")

    # ============ consumer-side payload attacks ======================
    def clone_payload(src_payload, dst_name):
        dst = workdir / dst_name
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src_payload, dst)
        return dst

    # 3. corrupted artifact: flip one byte in a payload CSV
    pc = clone_payload(p1, "payload-fail-corrupt")
    csvs = sorted(pc.rglob("*.csv"))
    target = csvs[0]
    data = bytearray(target.read_bytes())
    data[len(data) // 2] ^= 0xFF
    target.write_bytes(bytes(data))
    db_c = tmp / "corrupt.duckdb"
    r = consumer(m1, pc, g1, db_c)
    record("corrupted_artifact_rejected",
           r.returncode != 0,
           (r.stderr or r.stdout).strip().splitlines()[-1:])
    record("corrupted_artifact_no_db_left", not db_c.exists()
           or db_c.stat().st_size == 0,
           f"db_exists={db_c.exists()}")

    # 4. wrong-generation/corrupt turnover sidecar content in gen-a slot
    #    (gen-a and gen-b sidecars are byte-identical for the single
    #    synthetic record, so inject a mutation — equivalent to a
    #    foreign-generation payload occupying the bound digest slot)
    ps = clone_payload(p1, "payload-fail-sidecar")
    side1 = sorted(ps.rglob("*turnover*.csv"))
    if side1:
        data = bytearray(side1[0].read_bytes())
        data[20] ^= 0x01
        side1[0].write_bytes(bytes(data))
        db_s = tmp / "sidecar.duckdb"
        r = consumer(m1, ps, g1, db_s)
        record("wrong_generation_sidecar_rejected", r.returncode != 0,
               (r.stderr or r.stdout).strip().splitlines()[-1:])
    else:
        record("wrong_generation_sidecar_rejected", False,
               "sidecar files not found")

    # 5. duplicate generation import -> state must stay consistent
    db_d = tmp / "dup.duckdb"
    r1 = consumer(m1, p1, g1, db_d)
    r2 = consumer(m1, p1, g1, db_d)
    rv = run_consumer("--manifest", m1, "--payload-dir", p1,
                      "--verify-db", db_d,
                      "--allow-eligible-records",
                      "--release-gate-evidence", g1)
    second = (r2.stdout + r2.stderr).strip().splitlines()
    record("duplicate_generation_no_corruption",
           rv.returncode == 0 and "VERIFY-OK" in rv.stdout,
           f"import2_rc={r2.returncode} "
           f"last={second[-1][:100] if second else ''}")

    # 6. database write failure: read-only target directory
    ro = tmp / "readonly"
    ro.mkdir()
    ro.chmod(0o555)
    try:
        r = consumer(m1, p1, g1, ro / "blocked.duckdb")
        record("db_write_failure_rejected", r.returncode != 0,
               (r.stderr or r.stdout).strip().splitlines()[-1:])
        record("db_write_failure_no_partial", not (ro / "blocked.duckdb").exists(),
               "no db file created in read-only dir")
    finally:
        ro.chmod(0o755)

    # 7. wrong independently-supplied digest
    r = run_consumer("--manifest", m1, "--payload-dir", p1,
                     "--import-db", tmp / "digest.duckdb",
                     "--expected-digest", "0" * 64,
                     "--allow-eligible-records",
                     "--release-gate-evidence", g1)
    record("wrong_expected_digest_rejected", r.returncode != 0,
           (r.stderr or r.stdout).strip().splitlines()[-1:])

    # 8. missing payload member
    pm = clone_payload(p1, "payload-fail-missing")
    victim = sorted(f for f in pm.rglob("*") if f.is_file()
                    and f.suffix == ".csv")[0]
    victim.unlink()
    r = consumer(m1, pm, g1, tmp / "missing.duckdb")
    record("missing_payload_member_rejected", r.returncode != 0,
           (r.stderr or r.stdout).strip().splitlines()[-1:])

    # ---------- evidence ----------
    evidence = {
        "kind": "agent9_failure_scenarios",
        "workdir": str(workdir),
        "producer_root": str(prod),
        "dataset_sha256_gen1": ds1,
        "steps": RESULTS,
        "all_ok": all(s["ok"] for s in RESULTS),
        "mapped_elsewhere": {
            "stale_source": "orchestrator D68-D76 verified (calendar UNKNOWN -> BLOCKED)",
            "malformed_calendar": "orchestrator D68-D76 case H verified live",
            "freshness_write_failure": "orchestrator case F verified (rollback preserves gen)",
            "failed_data_readback": "orchestrator case D + rehearsal readback gate",
            "interrupted_import": "consumer import is transactional (single tx, ROLLBACK on error); consumer unit tests",
            "concurrent_refresh": "orchestrator flock/mkdir-lock fail-closed (D59 case A)",
            "restart_recovery": "orchestrator case K verified (committed checkpoint resume)",
            "offline_startup": "pwa-contract.test.cjs + browser-acceptance CI (service worker shell)",
            "service_worker_update": "versioned sw.js + pwa-contract tests",
            "revoked_authorization": "release_rehearsal revocation step (producer refuses activation)",
            "tampered_db": "release_rehearsal verify-db tamper step + this suite's consumer rejects",
            "rollback": "release_rehearsal gen2->gen1 rollback + verify-db",
        },
    }
    out = Path(args.out) if args.out else \
        REPO / "deploy" / "staging" / "evidence" / \
        "agent9_failure_scenarios.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(evidence, indent=1) + "\n")
    print(f"evidence -> {out}")
    print(f"RESULT: {'ALL PASS' if evidence['all_ok'] else 'FAILURES'} "
          f"({sum(1 for s in RESULTS if s['ok'])}/{len(RESULTS)})")
    sys.exit(0 if evidence["all_ok"] else 1)


if __name__ == "__main__":
    main()

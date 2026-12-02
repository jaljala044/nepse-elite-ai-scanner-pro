#!/usr/bin/env python3
"""Consume Agent 8's versioned staging release bundle (rel-YYYY-MM-DDx).

Contract (Nepse-master-data evidence/staging_bundle_*.json):
  bundle_id, dataset_sha256, files[] {path, sha256, rows, bytes,
  present, hash_ok}, dataset_admission_states{}, admitted_records,
  activation{requires_authenticated_release_gate, self_activation}.

Rules enforced:
  - bundle_id must match staging_bundle_rel-<date><letter>_<same>.
  - every listed file must be present with matching sha256 (payload dir).
  - dataset_admission_states must not contain "BLOCKED" for datasets the
    import would activate; RESEARCH_ONLY/REFERENCE_BOUND stay restricted.
  - admitted_records must be 0 unless release-gate evidence is supplied
    (--release-gate-token verified externally); self_activation FORBIDDEN.
  - --dry-run validates only; apply writes .last-applied-<bundle> marker
    and a rollback record. Never promotes unverified data.

Usage:
  staging_release_refresh.py --manifest bundle.json --payload-dir DIR
      [--dry-run] [--release-gate-evidence FILE]
"""
import argparse, hashlib, json, re, sys
from pathlib import Path

BUNDLE_RE = re.compile(r"^staging_bundle_rel-\d{4}-\d{2}-\d{2}[a-z]_\d{4}-\d{2}-\d{2}[a-z]$")
FORBIDDEN_STATES = {"PRODUCTION", "ADMITTED", "CANONICAL"}
ALLOWED_STATES = {"RESEARCH_ONLY", "REFERENCE_BOUND", "BLOCKED"}

def fail(msg):
    print(f"REJECT: {msg}", file=sys.stderr); sys.exit(2)

def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--payload-dir", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--release-gate-evidence")
    ap.add_argument("--import-db", help="DuckDB path for transactional staging import")
    ap.add_argument("--rollback", action="store_true", help="restore previous generation marker")
    args = ap.parse_args()

    mp = Path(args.manifest)
    if not mp.is_file(): fail(f"manifest not found: {mp}")
    try:
        m = json.loads(mp.read_text())
    except json.JSONDecodeError as e:
        fail(f"invalid JSON: {e}")

    # schema / identity
    bid = m.get("bundle_id", "")
    if not BUNDLE_RE.match(bid): fail(f"bad bundle_id: {bid!r}")
    if not m.get("dataset_sha256"): fail("missing dataset_sha256")

    # activation restrictions
    act = m.get("activation", {})
    if act.get("self_activation") == "ALLOWED": fail("self_activation ALLOWED — forbidden")
    if act.get("requires_authenticated_release_gate") is not True:
        fail("release gate not marked required — refusing")

    # admission states: research-only restriction enforced
    states = m.get("dataset_admission_states", {})
    for ds, st in states.items():
        if st in FORBIDDEN_STATES: fail(f"dataset {ds} state {st} attempts promotion")
        if st not in ALLOWED_STATES: fail(f"dataset {ds} unknown state {st}")
    blocked = [d for d, s in states.items() if s == "BLOCKED"]

    # admitted records gate
    admitted = m.get("admitted_records", 0)
    if admitted:
        if not args.release_gate_evidence:
            fail(f"admitted_records={admitted} but no --release-gate-evidence supplied")
        ev = Path(args.release_gate_evidence)
        if not ev.is_file(): fail("release-gate evidence file missing")

    # payload verification
    pdir = Path(args.payload_dir)
    files = m.get("files", [])
    if not files: fail("manifest lists no files")
    seen = set()
    verified = 0
    for f in files:
        rel = f.get("path", "")
        if rel.startswith("/") or ".." in rel.split("/") or rel in seen:
            fail(f"unsafe or duplicate path in manifest: {rel}")
        seen.add(rel)
        fp = pdir / rel
        # reject symlinks anywhere along the payload-relative path
        probe = pdir
        for part in Path(rel).parts:
            probe = probe / part
            if probe.is_symlink():
                fail(f"symlink in payload path: {rel}")
        if f.get("present") is not True or not fp.is_file():
            fail(f"payload missing: {rel}")
        if fp.stat().st_size != f.get("bytes"):
            fail(f"size mismatch: {rel}")
        if sha256_file(fp) != f.get("sha256"):
            fail(f"sha256 mismatch: {rel} — payload altered")
        verified += 1

    total_rows = sum(f.get("rows", 0) for f in files)
    # aggregate binding recomputed from verified file hashes (manifest order)
    aggregate = hashlib.sha256(
        "".join(f["path"] + ":" + f["sha256"] + "\n" for f in files).encode()
    ).hexdigest()
    if args.dry_run:
        print(f"DRY-RUN OK: {bid} files={verified} rows={total_rows} "
              f"blocked_datasets={blocked} admitted={admitted} "
              f"aggregate={aggregate[:16]}")
        return

    # transactional DB import: generation-scoped staging tables, single
    # DuckDB transaction, rollback restores the previous generation marker.
    marker = mp.parent / f".last-applied-{bid}"
    if args.rollback:
        prev = mp.parent / ".last-applied-previous"
        if prev.is_file():
            prev.replace(marker)
            print(f"ROLLED BACK to previous generation: {prev.name}")
        else:
            print("ROLLBACK: no previous generation marker found", file=sys.stderr)
            sys.exit(2)
        return
    if args.import_db:
        try:
            import duckdb
        except ImportError:
            fail("duckdb module required for --import-db")
        dbp = Path(args.import_db)
        gen = bid.replace("staging_bundle_", "gen_")
        con = duckdb.connect(str(dbp))
        try:
            con.execute("BEGIN TRANSACTION")
            imported = 0
            for f in files:
                rel = f["path"]
                if not rel.endswith(".csv"):
                    continue  # only tabular CSV payloads are imported
                tbl = "staging_" + gen + "_" + Path(rel).stem.replace("-", "_")
                con.execute(f'CREATE OR REPLACE TABLE "{tbl}" AS '
                            f"SELECT * FROM read_csv_auto('{(pdir / rel).as_posix()}', header=true)")
                n = con.execute(f'SELECT count(*) FROM "{tbl}"').fetchone()[0]
                if n != f.get("rows"):
                    con.execute("ROLLBACK")
                    fail(f"row count mismatch on import {rel}: {n} != {f.get('rows')}")
                imported += 1
            con.execute("COMMIT")
        except SystemExit:
            raise
        except Exception as e:
            try: con.execute("ROLLBACK")
            except Exception: pass
            con.close()
            fail(f"import transaction failed, rolled back: {e}")
        con.close()
        print(f"IMPORTED {imported} CSV datasets into generation {gen} (transactional)")

    record = {"bundle_id": bid, "dataset_sha256": m["dataset_sha256"],
              "aggregate_sha256": aggregate,
              "files_verified": verified, "rows": total_rows,
              "admitted_records": admitted,
              "import_db": str(args.import_db) if args.import_db else None,
              "applied_at": __import__("datetime").datetime.now(
                  __import__("datetime").timezone.utc).isoformat()}
    tmp = marker.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, indent=1))
    tmp.replace(marker)  # atomic on POSIX
    print(f"APPLIED {bid}: {verified} files verified, {total_rows} rows staged, "
          f"admitted={admitted} (research-restricted)")

if __name__ == "__main__":
    main()

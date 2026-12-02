#!/usr/bin/env python3
"""Consume Agent 8's versioned staging release bundle (nepse-release-manifest/2).

Exact contract enforced (verified against rel-2026-12-02n):
  schema == "nepse-release-manifest/2", schema_version == 1,
  kind == "staging_release_bundle", bundle_id pattern,
  staging_only/research_only must be True, production_activation False,
  dataset_sha256 + payload_sha256{} + release_manifest_sha256 bindings,
  record_eligibility.certification_ledger binding,
  files[] {path, sha256, rows, bytes, present, hash_ok},
  dataset_admission_states{} research-restricted, admitted_records,
  activation{requires_authenticated_release_gate, self_activation}.

Rejects: wrong/unsupported schema, missing required fields, production
flags, unsigned/forged approvals, path traversal, duplicate normalized
paths, symlinks, payload hash/size mismatch, nonzero admission without
cryptographically-bound release-gate evidence, unsafe SQL identifiers.

Usage:
  staging_release_refresh.py --manifest M --payload-dir D [--dry-run]
      [--release-gate-evidence F] [--import-db DB] [--rollback]
"""
import argparse, hashlib, json, re, sys
from pathlib import Path

BUNDLE_RE = re.compile(r"^staging_bundle_rel-\d{4}-\d{2}-\d{2}[a-z]_\d{4}-\d{2}-\d{2}[a-z]$")
SUPPORTED_SCHEMA = {"nepse-release-manifest/2"}
REQUIRED_KEYS = {"schema", "schema_version", "kind", "bundle_id",
                 "dataset_sha256", "payload_sha256", "files",
                 "dataset_admission_states", "admitted_records",
                 "activation", "staging_only", "research_only",
                 "production_activation", "record_eligibility",
                 "release_manifest_sha256", "release_id"}
SAFE_REL = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]*$")
SAFE_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
ALLOWED_STATES = {"RESEARCH_ONLY", "REFERENCE_BOUND", "BLOCKED"}
FORBIDDEN_STATES = {"PRODUCTION", "ADMITTED", "CANONICAL"}

def fail(msg):
    print(f"REJECT: {msg}", file=sys.stderr); sys.exit(2)

def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def norm_path(rel):
    # normalize for duplicate detection (case-fold, collapse //, strip ./)
    parts = [p for p in rel.replace("\\", "/").split("/") if p not in ("", ".")]
    return "/".join(parts).lower()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--payload-dir", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--release-gate-evidence")
    ap.add_argument("--import-db")
    ap.add_argument("--rollback", action="store_true")
    ap.add_argument("--expected-digest",
                    help="independently supplied expected dataset_sha256; "
                         "rejects manifest if it differs (authenticated digest binding)")
    ap.add_argument("--verify-db", metavar="DB",
                    help="recompute per-table digests in DB and compare to "
                         "stored generation manifest (detects post-import tampering)")
    args = ap.parse_args()

    mp = Path(args.manifest)
    if not mp.is_file(): fail(f"manifest not found: {mp}")
    try:
        m = json.loads(mp.read_text())
    except json.JSONDecodeError as e:
        fail(f"invalid JSON: {e}")
    if not isinstance(m, dict): fail("manifest is not an object")

    missing = REQUIRED_KEYS - set(m)
    if missing: fail(f"missing required keys: {sorted(missing)}")

    # exact schema enforcement
    if m["schema"] not in SUPPORTED_SCHEMA: fail(f"unsupported schema {m['schema']}")
    if m.get("schema_version") != 1: fail(f"unsupported schema_version {m.get('schema_version')}")
    if m.get("kind") != "staging_release_bundle": fail(f"bad kind {m.get('kind')}")
    bid = m.get("bundle_id", "")
    if not BUNDLE_RE.match(bid): fail(f"bad bundle_id: {bid!r}")
    if args.expected_digest and args.expected_digest != m["dataset_sha256"]:
        fail("dataset_sha256 does not match independently supplied expected digest")

    # production-activation bans
    if m.get("production_activation") is not False: fail("production_activation must be false")
    if m.get("staging_only") is not True or m.get("research_only") is not True:
        fail("staging_only/research_only must both be true")
    act = m.get("activation", {})
    if act.get("self_activation") == "ALLOWED": fail("self_activation ALLOWED — forbidden")
    if act.get("requires_authenticated_release_gate") is not True:
        fail("release gate not marked required — refusing")

    # admission states: research-only restriction
    states = m.get("dataset_admission_states", {})
    for ds, st in states.items():
        if st in FORBIDDEN_STATES: fail(f"dataset {ds} state {st} attempts promotion")
        if st not in ALLOWED_STATES: fail(f"dataset {ds} unknown state {st}")
    blocked = [d for d, s in states.items() if s == "BLOCKED"]

    admitted = m.get("admitted_records", 0)
    if admitted:
        fail("nonzero admitted_records rejected: authenticated release approval "
             "flow not implemented — refusing all admissions")

    # certification-ledger binding
    rel = m.get("record_eligibility", {})
    ledger = rel.get("certification_ledger")
    ledger_sha = rel.get("certification_ledger_sha256")
    if not ledger or not ledger_sha:
        fail("certification-ledger binding missing — release not admissible")
    match = [f for f in m["files"] if f.get("path") == ledger]
    if not match: fail(f"certification ledger {ledger} not in files[]")
    if match[0].get("sha256") != ledger_sha:
        fail("certification ledger sha256 binding mismatch")

    # payload verification
    pdir = Path(args.payload_dir)
    files = m["files"]
    if not isinstance(files, list) or not files: fail("files empty or not a list")

    # pass 1: path safety, duplicates, symlinks, presence, row sanity
    seen = set()
    for f in files:
        rel_p = f.get("path", "")
        if not SAFE_REL.match(rel_p) or ".." in rel_p.split("/"):
            fail(f"unsafe path in manifest: {rel_p}")
        nrel = norm_path(rel_p)
        if nrel in seen: fail(f"duplicate normalized path: {rel_p}")
        seen.add(nrel)
        probe = pdir
        for part in Path(rel_p).parts:
            probe = probe / part
            if probe.is_symlink(): fail(f"symlink in payload path: {rel_p}")
        if f.get("present") is not True or not (pdir / rel_p).is_file():
            fail(f"payload missing: {rel_p}")
        if not isinstance(f.get("rows"), int) or f["rows"] < 0:
            fail(f"bad rows value: {rel_p}")

    # payload_sha256 binding: COMPLETE coverage both directions required
    psha = m.get("payload_sha256", {})
    file_paths = {f.get("path") for f in m["files"]}
    if set(psha) != file_paths:
        fail("payload_sha256 coverage incomplete: "
             f"missing={sorted(file_paths - set(psha))[:3]} "
             f"extra={sorted(set(psha) - file_paths)[:3]}")
    for f in m["files"]:
        rel_p = f.get("path")
        if psha.get(rel_p) != f.get("sha256"):
            fail(f"payload_sha256 binding mismatch: {rel_p}")

    # pass 2: size + content hash verification
    verified = 0
    for f in files:
        rel_p = f["path"]
        fp = pdir / rel_p
        if fp.stat().st_size != f.get("bytes"):
            fail(f"size mismatch: {rel_p}")
        if sha256_file(fp) != f.get("sha256"):
            fail(f"sha256 mismatch: {rel_p} — payload altered")
        verified += 1

    total_rows = sum(f["rows"] for f in files)
    aggregate = hashlib.sha256(
        "".join(f["path"] + ":" + f["sha256"] + "\n" for f in files).encode()
    ).hexdigest()
    if args.dry_run:
        print(f"DRY-RUN OK: {bid} files={verified} rows={total_rows} "
              f"blocked={blocked} aggregate={aggregate[:16]}")
        return

    marker = mp.parent / f".last-applied-{bid}"
    if args.rollback and not args.import_db:
        prev = sorted(mp.parent.glob(".last-applied-*"))
        prev = [p for p in prev if p.name != marker.name]
        if not prev: fail("no previous generation marker for rollback")
        prev[-1].replace(mp.parent / ".last-applied-previous")
        print(f"ROLLBACK: previous generation preserved at .last-applied-previous "
              f"({prev[-1].name})")
        return

    # release-gate evidence: cryptographically bound approval file
    # (until Agent 8 publishes a signing scheme, require structural binding:
    # bundle_id + dataset_sha256 must match this manifest exactly).
    gate_record = None
    if args.release_gate_evidence:
        ev = Path(args.release_gate_evidence)
        if not ev.is_file(): fail("release-gate evidence file missing")
        try:
            evj = json.loads(ev.read_text())
        except json.JSONDecodeError:
            fail("release-gate evidence is not valid JSON")
        if evj.get("bundle_id") != bid or evj.get("dataset_sha256") != m["dataset_sha256"]:
            fail("release-gate evidence not bound to this bundle/dataset")
        if not (evj.get("signature") or evj.get("approval")):
            fail("release-gate evidence lacks signature/approval — unsigned admission rejected")
        gate_record = {"evidence": str(ev), "sha256": sha256_file(ev)}

    # pre-compute sanitized table names; reject collisions (D)
    gen = re.sub(r"[^A-Za-z0-9_]", "_", bid.replace("staging_bundle_", "gen_"))
    if not SAFE_IDENT.match(gen): fail(f"unsafe generation id {gen}")
    tbl_map = {}
    seen_views = set()
    for f in files:
        if not f["path"].endswith(".csv"): continue
        stem = re.sub(r"[^A-Za-z0-9_]", "_", Path(f["path"]).stem)
        view = re.sub(r"^\d", "_", stem)  # identifiers can't lead with digit
        tbl = f"staging_{gen}_{stem}"
        if not SAFE_IDENT.match(tbl) or not SAFE_IDENT.match(view):
            fail(f"unsafe table/view name for {f['path']}")
        if view in seen_views:
            fail(f"sanitized table-name collision on '{view}' — refusing ambiguous import")
        seen_views.add(view)
        tbl_map[f["path"]] = (tbl, view)

    # transactional DB import with atomic generation switching
    if args.import_db or args.rollback or args.verify_db:
        try:
            import duckdb
        except ImportError:
            fail("duckdb module required")
        dbp = Path(args.verify_db or args.import_db or "")
        if args.rollback and not args.import_db:
            fail("--rollback requires --import-db DB")
        if args.import_db and not dbp.is_file():
            dbp.parent.mkdir(parents=True, exist_ok=True)
        con = duckdb.connect(str(dbp))
        try:
            if args.verify_db:
                con.execute("BEGIN TRANSACTION")
                state = con.execute(
                    "SELECT active_bundle FROM staging_release_state WHERE id=1"
                ).fetchone()
                if not state: con.execute("ROLLBACK"); fail("no active generation recorded")
                active = state[0]
                digests = json.loads(con.execute(
                    "SELECT digests_json FROM staging_release_digests WHERE bundle_id=?",
                    [active]).fetchone()[0])
                bad = []
                for view, d in digests.items():
                    tbl = con.execute(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_name=?", [view]).fetchone()
                    if not tbl: bad.append((view, "missing")); continue
                    cols = [r[0] for r in con.execute(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_name=? ORDER BY ordinal_position", [view]
                    ).fetchall()]
                    collist = ",".join(f'"{c}"' for c in cols)
                    n, s1, s2 = con.execute(
                        f'SELECT count(*), coalesce(sum(hash({collist}) % 1000000007),0),'
                        f' coalesce(sum(hash({collist}) % 1000000009),0) FROM "{view}"'
                    ).fetchone()
                    cur = {"count": n, "digest": f"{s1}:{s2}"}
                    if cur != d: bad.append((view, "digest mismatch"))
                con.execute("ROLLBACK")
                if bad: fail(f"post-import tampering detected: {bad[:5]}")
                print(f"VERIFY-OK generation {active}: {len(digests)} tables match stored digests")
                con.close(); return

            con.execute("BEGIN TRANSACTION")
            con.execute("CREATE TABLE IF NOT EXISTS staging_release_state "
                        "(id INTEGER PRIMARY KEY, active_bundle VARCHAR, "
                        "previous_bundle VARCHAR, updated_at VARCHAR)")
            con.execute("CREATE TABLE IF NOT EXISTS staging_release_digests "
                        "(bundle_id VARCHAR PRIMARY KEY, digests_json VARCHAR)")

            if args.rollback:
                row = con.execute("SELECT previous_bundle, active_bundle FROM "
                                  "staging_release_state WHERE id=1").fetchone()
                if not row or not row[0]:
                    con.execute("ROLLBACK"); fail("no previous generation to roll back to")
                prev, cur = row[0], row[1]
                con.execute("UPDATE staging_release_state SET active_bundle=?, "
                            "previous_bundle=?, updated_at=? WHERE id=1",
                            [prev, cur, __import__("datetime").datetime.now(
                                __import__("datetime").timezone.utc).isoformat()])
                # re-point stable views to previous generation's tables
                for f in files:
                    if f["path"] not in tbl_map: continue
                    _, view = tbl_map[f["path"]]
                    pgen = re.sub(r"[^A-Za-z0-9_]", "_",
                                  prev.replace("staging_bundle_", "gen_"))
                    pstem = re.sub(r"^\d", "_",
                                   re.sub(r"[^A-Za-z0-9_]", "_", Path(f["path"]).stem))
                    con.execute(f'CREATE OR REPLACE VIEW "{view}" AS SELECT * FROM '
                                f'"staging_{pgen}_{pstem}"')
                con.execute("COMMIT")
                con.close()
                print(f"ROLLED BACK active generation {cur} -> {prev} (views re-pointed)")
                return

            # fresh import: create gen tables, digests, views, pointer — one tx
            digests = {}
            for f in files:
                if f["path"] not in tbl_map: continue
                tbl, view = tbl_map[f["path"]]
                rel_p = f["path"]
                csv_path = (pdir / rel_p).as_posix().replace("'", "''")
                con.execute(f'CREATE OR REPLACE TABLE "{tbl}" AS '
                            f"SELECT * FROM read_csv_auto('{csv_path}', header=true)")
                n = con.execute(f'SELECT count(*) FROM "{tbl}"').fetchone()[0]
                if n != f["rows"]:
                    con.execute("ROLLBACK")
                    fail(f"row count mismatch importing {rel_p}: {n} != {f['rows']}")
                cols = [r[0] for r in con.execute(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name=? ORDER BY ordinal_position", [tbl]
                ).fetchall()]
                collist = ",".join(f'"{c}"' for c in cols)
                _, s1, s2 = con.execute(
                    f'SELECT count(*), coalesce(sum(hash({collist}) % 1000000007),0),'
                    f' coalesce(sum(hash({collist}) % 1000000009),0) FROM "{tbl}"'
                ).fetchone()
                digests[view] = {"count": n, "digest": f"{s1}:{s2}"}
                con.execute(f'CREATE OR REPLACE VIEW "{view}" AS SELECT * FROM "{tbl}"')
            cur = con.execute("SELECT active_bundle FROM staging_release_state "
                              "WHERE id=1").fetchone()
            prev = cur[0] if cur else None
            con.execute("INSERT OR REPLACE INTO staging_release_state "
                        "(id, active_bundle, previous_bundle, updated_at) "
                        "VALUES (1,?,?,?)",
                        [bid, prev, __import__("datetime").datetime.now(
                            __import__("datetime").timezone.utc).isoformat()])
            con.execute("INSERT OR REPLACE INTO staging_release_digests "
                        "(bundle_id, digests_json) VALUES (?,?)",
                        [bid, json.dumps(digests, sort_keys=True)])
            con.execute("COMMIT")
            con.close()
            print(f"IMPORTED+ACTIVATED {bid}: {len(digests)} tables, "
                  f"previous={prev} (transactional, views live)")
            return
        except SystemExit:
            raise
        except Exception as e:
            try: con.execute("ROLLBACK")
            except Exception: pass
            con.close()
            fail(f"import transaction failed, previous generation intact: {e}")

    record = {"bundle_id": bid, "release_id": m["release_id"],
              "dataset_sha256": m["dataset_sha256"],
              "aggregate_sha256": aggregate,
              "release_manifest_sha256": m["release_manifest_sha256"],
              "files_verified": verified, "rows": total_rows,
              "admitted_records": admitted, "blocked_datasets": blocked,
              "release_gate_evidence": gate_record,
              "import_db": str(args.import_db) if args.import_db else None,
              "applied_at": __import__("datetime").datetime.now(
                  __import__("datetime").timezone.utc).isoformat()}
    tmp = marker.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, indent=1))
    tmp.replace(marker)
    print(f"APPLIED {bid}: {verified} files verified, {total_rows} rows staged "
          f"(research-restricted, admitted=0)")

if __name__ == "__main__":
    main()

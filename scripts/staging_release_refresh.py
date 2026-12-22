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

# explicit column schema policy: identifiers must never be numerically typed
# (leading zeros / large ids), financial values keep Decimal precision
IDENTIFIER_COL = re.compile(
    r"(symbol|isin|scrip|account|^id$|_id$|buyer|seller|classification|"
    r"candidate_set|source_id|source_record|provenance_ref|transact_no|"
    r"price_basis|verification_status|"
    r"batch|group|broker_code|broker_id|application_id|event_kind|"
    r"instrument_class|lifecycle_class|population|session_status|"
    r"geometry_status|ohlc_order_class|agent5_broker_adjudication|"
    r"identity_status|methodology_version|source$|interval|evidence|"
    r"approval_status|event_decision|record_decision|streak_direction|"
    r"streak_truncation|arithmetic|p355_class|match_class|"
    r"unit_verification|generic_corroboration|approval_language|"
    r"book_close_mentioned|effective_mentioned|snapshot_active_status|"
    r"ticker_sid_conflicts|first_time|last_time|documents|amounts|"
    r"fy_plausible|reason)", re.I)
MONEY_COL = re.compile(
    r"(turnover|amount$|^amount$|price$|^price$|value$|^value$|"
    r"pct$|percent|ratio|market_cap|adjusted_close|"
    r"(^|_)(open|high|low|close|nav|eps|pe|pb|ltp)$)", re.I)
INT_COL = re.compile(
    r"(volume|quantity|qty|shares|count|votes|days|events|ties|"
    r"records|expected|missing|bucket_min|extracted)$", re.I)
DATE_COL = re.compile(r"(date|_at|timestamp)$", re.I)
MONEY_TYPE = "DECIMAL(38,9)"
INT_TYPE = "BIGINT"


def col_policy(name, inferred):
    """Map CSV column -> explicit DuckDB type. Policy wins over inference."""
    if IDENTIFIER_COL.search(name):
        return "VARCHAR"
    if MONEY_COL.search(name) and inferred not in ("DATE", "TIMESTAMP",
                                                 "TIMESTAMP WITH TIME ZONE"):
        return MONEY_TYPE
    if INT_COL.search(name):
        return INT_TYPE
    return inferred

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
    ap.add_argument("--expected-active-bundle",
                    help="required active bundle identity for a guarded rollback")
    ap.add_argument("--expected-digest",
                    help="independently supplied expected dataset_sha256; "
                         "REQUIRED for --import-db (authenticated digest binding)")
    ap.add_argument("--expected-aggregate",
                    help="independently supplied expected payload aggregate "
                         "sha256; rejects if recomputed actual aggregate differs")
    ap.add_argument("--verify-db", metavar="DB",
                    help="recompute per-table digests in DB and compare to "
                         "stored generation manifest (detects post-import tampering)")
    ap.add_argument("--expected-state-digest",
                    help="authenticated sha256 of stored generation manifest; "
                         "verify-db rejects if stored metadata was modified")
    ap.add_argument("--allow-eligible-records", action="store_true",
                    help="accept record_eligibility.eligible_records>0 ONLY "
                         "when --release-gate-evidence binds this exact "
                         "bundle; without it nonzero eligibility is rejected")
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

    # certification-ledger + summary binding (both mandatory)
    rel = m.get("record_eligibility", {})
    ledger = rel.get("certification_ledger")
    ledger_sha = rel.get("certification_ledger_sha256")
    summary = rel.get("certification_summary")
    summary_sha = rel.get("certification_summary_sha256")
    if not ledger or not ledger_sha:
        fail("certification-ledger binding missing — release not admissible")
    if not summary or not summary_sha:
        fail("certification-summary binding missing — release not admissible")
    for req_path, req_sha, label in (
            (ledger, ledger_sha, "certification ledger"),
            (summary, summary_sha, "certification summary")):
        match = [f for f in m["files"] if f.get("path") == req_path]
        if not match: fail(f"{label} {req_path} not in files[]")
        if match[0].get("sha256") != req_sha:
            fail(f"{label} sha256 binding mismatch")
    # turnover sidecar binding (nepse-turnover-reader/1): when the manifest
    # declares a generation-bound sidecar, the declared path must appear in
    # files[] with exactly the declared sha256 — generic per-file hashing
    # alone does not bind the sidecar to record_eligibility.
    ts_path = rel.get("turnover_sidecar")
    ts_sha = rel.get("turnover_sidecar_sha256")
    if ts_path or ts_sha:
        if not ts_path or not ts_sha:
            fail("turnover sidecar declared incompletely "
                 "(path and sha256 both required)")
        match = [f for f in m["files"] if f.get("path") == ts_path]
        if not match:
            fail(f"turnover sidecar {ts_path} not in files[]")
        if match[0].get("sha256") != ts_sha:
            fail("turnover sidecar sha256 binding mismatch")
    elig = rel.get("eligible_records", 0)
    if elig and not args.allow_eligible_records:
        fail("eligible_records nonzero — record admission not authorized "
             "(pass --allow-eligible-records with bound gate evidence "
             "to accept certification-eligible records)")

    # payload verification
    pdir = Path(args.payload_dir)
    if pdir.is_symlink():
        fail("payload-dir itself is a symlink — refusing")
    pdir = pdir.resolve()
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
        fp = pdir / rel_p
        if f.get("present") is not True or not fp.is_file():
            fail(f"payload missing: {rel_p}")
        if not fp.resolve().is_relative_to(pdir):
            fail(f"payload path escapes payload-dir: {rel_p}")
        if f.get("hash_ok") is not True:
            fail(f"payload not hash-verified by producer: {rel_p}")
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

    # S03/F02: undeclared payload rejection — every file physically
    # present in the payload dir must be declared in files[] (or be
    # the generation manifest.json, bound separately via
    # release_manifest_sha256). Smuggled datasets or substituted
    # certification evidence cannot ride along unverified.
    declared = set(file_paths)
    undeclared = []
    for fp in sorted(pdir.rglob("*")):
        if not fp.is_file():
            continue
        rel = fp.relative_to(pdir).as_posix()
        if rel == "manifest.json":
            continue
        if rel not in declared:
            undeclared.append(rel)
    if undeclared:
        fail(f"undeclared payload files present: {undeclared[:5]}")

    # when the generation manifest is carried in the payload it must
    # be byte-identical to the digest the bundle manifest binds —
    # substituted generation manifests are rejected.
    gmanifest = pdir / "manifest.json"
    if gmanifest.is_file():
        declared_manifest_sha = m.get("release_manifest_sha256")
        if (not isinstance(declared_manifest_sha, str)
                or not re.fullmatch(r"[0-9a-f]{64}", declared_manifest_sha)):
            fail("release_manifest_sha256 missing or malformed while manifest.json is present")
        if sha256_file(gmanifest) != declared_manifest_sha:
            fail("release_manifest_sha256 mismatch — generation manifest "
                 "substituted or altered")

    # pass 2: size + content hash verification (record ACTUAL hashes)
    verified = 0
    actual_sha = {}
    for f in files:
        rel_p = f["path"]
        fp = pdir / rel_p
        if fp.stat().st_size != f.get("bytes"):
            fail(f"size mismatch: {rel_p}")
        actual = sha256_file(fp)
        if actual != f.get("sha256"):
            fail(f"sha256 mismatch: {rel_p} — payload altered")
        actual_sha[rel_p] = actual
        verified += 1

    # independently recompute producer dataset_sha256 from ACTUAL verified
    # bytes using Agent 8's exact algorithm: sha256 over sorted
    # "path:sha256\n" lines of all hash-verified payload files
    producer_digest = hashlib.sha256(
        "".join(f"{p}:{actual_sha[p]}\n" for p in sorted(actual_sha))
        .encode()).hexdigest()
    if producer_digest != m["dataset_sha256"]:
        fail("recomputed dataset digest differs from manifest dataset_sha256 "
             "— payload/manifest binding broken")

    # certification summary: verify generation identity + canonical bindings
    try:
        cs = json.loads((pdir / summary).read_text())
    except Exception as e:
        fail(f"certification summary unreadable: {e}")
    if not isinstance(cs, dict):
        fail("certification summary is not an object")
    gen_id = m.get("release_id") or m.get("generation_id")
    if cs.get("generation_id") not in (None, gen_id):
        fail("certification summary generation_id mismatch")
    want_canon = hashlib.sha256(
        "".join(f"{f['path']}:{f['sha256']}\n" for f in files
                if f["path"].startswith("canonical/")).encode()).hexdigest()
    if cs.get("canonical_files_sha256") and cs["canonical_files_sha256"] != want_canon:
        fail("certification summary canonical_files_sha256 mismatch")

    total_rows = sum(f["rows"] for f in files)
    # complete payload digest over ACTUAL verified bytes, bound to the
    # certification ledger and admission-state summary
    agg_src = "".join(f"{p}:{actual_sha[p]}\n" for p in sorted(actual_sha))
    agg_src += f"ledger:{ledger}:{ledger_sha}\n"
    agg_src += "states:" + json.dumps(states, sort_keys=True) + "\n"
    agg_src += f"admitted:{admitted}\n"
    aggregate = hashlib.sha256(agg_src.encode()).hexdigest()
    if args.expected_aggregate and args.expected_aggregate != aggregate:
        fail("recomputed payload aggregate does not match authenticated "
             "expected aggregate — actual content differs from declaration")

    # No cryptographic release-gate verifier is implemented in this consumer.
    # A truthy approval/signature field is not authentication. Keep all
    # certification-eligible rows blocked on every path (dry-run, marker
    # rollback and DB import) until a trusted signature verifier is deployed.
    if elig:
        fail("eligible_records>0 blocked: release-gate-evidence cannot be authenticated; "
             "cryptographic release-gate verifier unavailable; no admission "
             "or activation is authorized")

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

    # certification-eligible records require BOTH the explicit opt-in
    # AND cryptographically-bound gate evidence for this exact bundle
    if elig and not gate_record:
        fail("eligible_records>0 requires --release-gate-evidence bound "
             "to this bundle — unauthenticated eligibility rejected")

    # pre-compute sanitized table names; reject collisions (D)
    gen = re.sub(r"[^A-Za-z0-9_]", "_", bid.replace("staging_bundle_", "gen_"))
    if not SAFE_IDENT.match(gen): fail(f"unsafe generation id {gen}")
    tbl_map = {}
    seen_views = set()   # case-insensitive: DuckDB idents are case-insensitive
    seen_tbls = set()
    for f in files:
        if not f["path"].endswith(".csv"): continue
        stem = re.sub(r"[^A-Za-z0-9_]", "_", Path(f["path"]).stem)
        view = re.sub(r"^\d", "_", stem)  # identifiers can't lead with digit
        tbl = f"staging_{gen}_{stem}"
        if not SAFE_IDENT.match(tbl) or not SAFE_IDENT.match(view):
            fail(f"unsafe table/view name for {f['path']}")
        if view.lower() in seen_views or tbl.lower() in seen_tbls:
            fail(f"case-insensitive identifier collision on '{f['path']}' "
                 "— refusing ambiguous import")
        seen_views.add(view.lower()); seen_tbls.add(tbl.lower())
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
        if args.rollback and not args.expected_active_bundle:
            fail("--rollback requires --expected-active-bundle")
        if args.expected_active_bundle and not args.rollback:
            fail("--expected-active-bundle requires --rollback")
        if args.import_db and not args.rollback and not args.expected_digest:
            fail("certified import requires --expected-digest "
                 "(authenticated release digest binding); fixture testing "
                 "must pass the digest explicitly")
        if args.import_db and not dbp.is_file():
            dbp.parent.mkdir(parents=True, exist_ok=True)
        con = duckdb.connect(str(dbp))

        def table_schema(tname):
            """Return [(name, type)] ordered; reject unsafe column identifiers."""
            rows = con.execute(
                "SELECT column_name, data_type FROM information_schema.columns "
                "WHERE table_name=? ORDER BY ordinal_position", [tname]
            ).fetchall()
            out = []
            for name, typ in rows:
                if (not name or len(name) > 128
                        or any(ord(ch) < 32 or ch == '"' for ch in name)):
                    fail(f"unsafe column identifier {name!r} in {tname}")
                out.append((name, str(typ)))
            return out

        def digest_of(tname, schema):
            collist = ",".join(f'"{c}"' for c, _ in schema)
            n, s1, s2 = con.execute(
                f'SELECT count(*), coalesce(sum(hash({collist}) % 1000000007),0),'
                f' coalesce(sum(hash({collist}) % 1000000009),0) FROM "{tname}"'
            ).fetchone()
            return {"count": n, "digest": f"{s1}:{s2}"}

        def load_gen_manifest(bundle_id):
            row = con.execute(
                "SELECT manifest_json FROM staging_release_generations "
                "WHERE bundle_id=?", [bundle_id]).fetchone()
            return json.loads(row[0]) if row else None

        def audit_gen(gm, check_views=True):
            """Return list of (view, problem). check_views verifies live view
            definitions — only valid for the ACTIVE generation."""
            bad = []
            for view, info in gm["views"].items():
                tbl = info["table"]
                exists = con.execute(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_name=?", [tbl]).fetchone()
                if not exists: bad.append((view, "table missing")); continue
                if check_views:
                    vdef = con.execute(
                        "SELECT sql FROM duckdb_views() WHERE view_name=?",
                        [view]).fetchone()
                    if (not vdef
                            or not re.search(r"\b" + re.escape(tbl) + r"\b",
                                             vdef[0])):
                        bad.append((view, "view not pointing at stored "
                                         "generation table")); continue
                schema = table_schema(tbl)
                actual_cols = {c: t for c, t in schema}
                if actual_cols != info["columns"]:
                    bad.append((view, "schema/type mismatch")); continue
                d = digest_of(tbl, schema)
                if d != info["digest"]:
                    bad.append((view, "digest mismatch"))
            return bad

        try:
            con.execute("BEGIN TRANSACTION")
            con.execute("CREATE TABLE IF NOT EXISTS staging_release_state "
                        "(id INTEGER PRIMARY KEY, active_bundle VARCHAR, "
                        "previous_bundle VARCHAR, updated_at VARCHAR)")
            con.execute("CREATE TABLE IF NOT EXISTS staging_release_digests "
                        "(bundle_id VARCHAR PRIMARY KEY, digests_json VARCHAR)")
            con.execute("CREATE TABLE IF NOT EXISTS staging_release_generations "
                        "(bundle_id VARCHAR PRIMARY KEY, gen_id VARCHAR, "
                        "aggregate_sha256 VARCHAR, manifest_json VARCHAR, "
                        "created_at VARCHAR)")

            if args.verify_db:
                state = con.execute(
                    "SELECT active_bundle FROM staging_release_state WHERE id=1"
                ).fetchone()
                if not state: con.execute("ROLLBACK"); fail("no active generation recorded")
                active = state[0]
                gm = load_gen_manifest(active)
                if not gm: con.execute("ROLLBACK"); fail("no stored manifest for active generation")
                if args.expected_state_digest:
                    sd = hashlib.sha256(json.dumps(
                        gm, sort_keys=True).encode()).hexdigest()
                    if sd != args.expected_state_digest:
                        con.execute("ROLLBACK")
                        fail("stored generation manifest does not match "
                             "authenticated expected state digest")
                bad = audit_gen(gm)
                con.execute("ROLLBACK")
                if bad: fail(f"post-import tampering detected: {bad[:5]}")
                print(f"VERIFY-OK generation {active}: {len(gm['views'])} tables "
                      "match stored schema+digests")
                con.close(); return

            if args.rollback:
                row = con.execute("SELECT previous_bundle, active_bundle FROM "
                                  "staging_release_state WHERE id=1").fetchone()
                if not row or not row[0]:
                    con.execute("ROLLBACK"); fail("no previous generation to roll back to")
                prev, cur = row[0], row[1]
                if cur != args.expected_active_bundle:
                    con.execute("ROLLBACK")
                    fail("active bundle changed since attempted import; "
                         f"expected {args.expected_active_bundle}, found {cur}; "
                         "rollback refused")
                prev_gm = load_gen_manifest(prev)
                cur_gm = load_gen_manifest(cur)
                if not prev_gm:
                    con.execute("ROLLBACK"); fail("previous generation has no stored manifest")
                # refuse rollback if the previous generation's stored data no
                # longer verifies — never restore corrupt data
                prev_bad = audit_gen(prev_gm, check_views=False)
                if prev_bad:
                    con.execute("ROLLBACK")
                    fail(f"previous generation {prev} fails integrity audit "
                         f"{prev_bad[:3]} — rollback refused, current "
                         "generation remains active")
                # drop ALL views exposed by either generation, then restore
                # previous generation's views from ITS OWN stored manifest
                drop = set()
                if cur_gm: drop.update(cur_gm["views"])
                drop.update(prev_gm["views"])
                for v in drop:
                    con.execute(f'DROP VIEW IF EXISTS "{v}"')
                for view, info in prev_gm["views"].items():
                    con.execute(f'CREATE VIEW "{view}" AS SELECT * FROM "{info["table"]}"')
                con.execute("UPDATE staging_release_state SET active_bundle=?, "
                            "previous_bundle=?, updated_at=? WHERE id=1",
                            [prev, cur, __import__("datetime").datetime.now(
                                __import__("datetime").timezone.utc).isoformat()])
                con.execute("COMMIT")
                con.close()
                print(f"ROLLED BACK active generation {cur} -> {prev} "
                      "(views restored from stored generation manifest)")
                return

            # ---- certified import: immutable per-generation manifest ----
            gen_manifest = {"bundle_id": bid, "gen_id": gen,
                            "aggregate_sha256": aggregate, "views": {}}
            digests = {}
            for f in files:
                if f["path"] not in tbl_map: continue
                tbl, view = tbl_map[f["path"]]
                rel_p = f["path"]
                csv_path = (pdir / rel_p).as_posix().replace("'", "''")

                # two-pass typed read: pass 1 infer, pass 2 enforce explicit
                # column schema so identifiers keep exact text (leading zeros)
                # and financials keep Decimal precision
                inferred = con.execute(
                    f"DESCRIBE SELECT * FROM read_csv_auto('{csv_path}', "
                    "header=true)").fetchall()
                colspec = {}
                for cname, ctype, *_ in inferred:
                    if (not cname or len(cname) > 128
                            or any(ord(ch) < 32 or ch in "'\"" for ch in cname)):
                        fail(f"unsafe column identifier {cname!r} in {rel_p}")
                    colspec[cname] = col_policy(cname, ctype)
                cols_sql = ",".join(
                    "'" + c.replace("'", "''") + "':'" + t + "'"
                    for c, t in colspec.items())
                con.execute(
                    f'CREATE OR REPLACE TABLE "{tbl}" AS SELECT * FROM '
                    f"read_csv('{csv_path}', header=true, "
                    f"columns={{{cols_sql}}})")
                schema = table_schema(tbl)
                collist = ",".join(f'"{c}"' for c, _ in schema)
                n = con.execute(f'SELECT count(*) FROM "{tbl}"').fetchone()[0]
                if n != f["rows"]:
                    con.execute("ROLLBACK")
                    fail(f"row count mismatch importing {rel_p}: {n} != {f['rows']}")
                d = digest_of(tbl, schema)
                digests[view] = d
                gen_manifest["views"][view] = {
                    "table": tbl,
                    "columns": {c: t for c, t in schema},
                    "digest": d}
                con.execute(f'CREATE OR REPLACE VIEW "{view}" AS SELECT * FROM "{tbl}"')

            # TOCTOU guard: payloads must not change between verification and
            # import — re-hash every file inside the transaction
            for f in files:
                rel_p = f["path"]
                if sha256_file(pdir / rel_p) != actual_sha[rel_p]:
                    con.execute("ROLLBACK")
                    fail(f"payload changed during import: {rel_p}")

            # immutable generation record: identical resubmit = idempotent,
            # conflicting content under same bundle id = rejected
            existing = con.execute(
                "SELECT manifest_json, aggregate_sha256 FROM "
                "staging_release_generations WHERE bundle_id=?", [bid]).fetchone()
            if existing:
                stored_manifest = json.loads(existing[0])
                if (existing[1] == aggregate
                        and stored_manifest.get("views") == gen_manifest["views"]):
                    cur = con.execute(
                        "SELECT active_bundle FROM staging_release_state WHERE id=1"
                    ).fetchone()
                    active = cur[0] if cur else None
                    if active == bid:
                        # Already active: leave the verified live state untouched.
                        con.execute("ROLLBACK")
                        con.close()
                        print(f"IDEMPOTENT {bid}: identical generation is already active")
                        return
                    # A prior attempt may have rolled back the active pointer
                    # after health/readback failure while retaining this
                    # immutable generation row. The payload and every table
                    # have just been re-imported and digested above; verify
                    # the stored generation record before reactivating it.
                    bad = audit_gen(gen_manifest, check_views=True)
                    if bad:
                        con.execute("ROLLBACK")
                        fail(f"existing generation cannot be reactivated; audit failed: {bad[:5]}")
                    prev = active
                    prev_gm = load_gen_manifest(prev) if prev else None
                    obsolete = (set(prev_gm["views"]) - set(gen_manifest["views"])
                                if prev_gm else set())
                    for v in obsolete:
                        con.execute(f'DROP VIEW IF EXISTS "{v}"')
                    con.execute(
                        "INSERT INTO staging_release_state "
                        "(id, active_bundle, previous_bundle, updated_at) "
                        "VALUES (1,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                        "active_bundle=excluded.active_bundle, "
                        "previous_bundle=excluded.previous_bundle, "
                        "updated_at=excluded.updated_at",
                        [bid, prev, __import__("datetime").datetime.now(
                            __import__("datetime").timezone.utc).isoformat()])
                    con.execute("COMMIT")
                    con.close()
                    print(f"REACTIVATED {bid}: verified stored generation; previous={prev}")
                    return
                con.execute("ROLLBACK")
                fail(f"generation id {bid} already exists with DIFFERENT content "
                     "— refusing to overwrite accepted generation")

            # determine previous generation BEFORE pointer update
            cur = con.execute("SELECT active_bundle FROM staging_release_state "
                              "WHERE id=1").fetchone()
            prev = cur[0] if cur else None

            # remove obsolete views: views exposed by previous generation that
            # are absent from the new generation must not remain current
            prev_gm = load_gen_manifest(prev) if prev else None
            obsolete = set(prev_gm["views"]) - set(gen_manifest["views"]) if prev_gm else set()
            for v in obsolete:
                con.execute(f'DROP VIEW IF EXISTS "{v}"')

            con.execute("INSERT INTO staging_release_state "
                        "(id, active_bundle, previous_bundle, updated_at) "
                        "VALUES (1,?,?,?) "
                        "ON CONFLICT(id) DO UPDATE SET active_bundle=excluded.active_bundle,"
                        " previous_bundle=excluded.previous_bundle,"
                        " updated_at=excluded.updated_at",
                        [bid, prev, __import__("datetime").datetime.now(
                            __import__("datetime").timezone.utc).isoformat()])
            con.execute("INSERT INTO staging_release_generations "
                        "(bundle_id, gen_id, aggregate_sha256, manifest_json, created_at) "
                        "VALUES (?,?,?,?,?)",
                        [bid, gen, aggregate,
                         json.dumps({"views": gen_manifest["views"]}, sort_keys=True),
                         __import__("datetime").datetime.now(
                             __import__("datetime").timezone.utc).isoformat()])
            con.execute("INSERT INTO staging_release_digests "
                        "(bundle_id, digests_json) VALUES (?,?)",
                        [bid, json.dumps(digests, sort_keys=True)])
            con.execute("COMMIT")
            con.close()
            print(f"IMPORTED+ACTIVATED {bid}: {len(digests)} tables, "
                  f"previous={prev} (transactional, views live, "
                  f"obsolete_views_dropped={len(obsolete)})")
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
              "eligible_records": elig,
              "release_gate_evidence": gate_record,
              "import_db": str(args.import_db) if args.import_db else None,
              "applied_at": __import__("datetime").datetime.now(
                  __import__("datetime").timezone.utc).isoformat()}
    tmp = marker.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, indent=1))
    tmp.replace(marker)
    print(f"APPLIED {bid}: {verified} files verified, {total_rows} rows staged "
          f"(research-restricted, admitted=0, eligible={elig})")

if __name__ == "__main__":
    main()

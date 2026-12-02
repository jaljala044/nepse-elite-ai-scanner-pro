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
    verified = 0
    for f in files:
        rel = f.get("path", "")
        if rel.startswith("/") or ".." in rel.split("/"):
            fail(f"unsafe path in manifest: {rel}")
        fp = pdir / rel
        if f.get("present") is not True or not fp.is_file():
            fail(f"payload missing: {rel}")
        if fp.stat().st_size != f.get("bytes"):
            fail(f"size mismatch: {rel}")
        if sha256_file(fp) != f.get("sha256"):
            fail(f"sha256 mismatch: {rel} — payload altered")
        verified += 1

    total_rows = sum(f.get("rows", 0) for f in files)
    if args.dry_run:
        print(f"DRY-RUN OK: {bid} files={verified} rows={total_rows} "
              f"blocked_datasets={blocked} admitted={admitted}")
        return

    # transactional apply: write marker + rollback record atomically
    marker = mp.parent / f".last-applied-{bid}"
    record = {"bundle_id": bid, "dataset_sha256": m["dataset_sha256"],
              "files_verified": verified, "rows": total_rows,
              "admitted_records": admitted,
              "applied_at": __import__("datetime").datetime.now(
                  __import__("datetime").timezone.utc).isoformat()}
    tmp = marker.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, indent=1))
    tmp.replace(marker)  # atomic on POSIX
    print(f"APPLIED {bid}: {verified} files verified, {total_rows} rows staged, "
          f"admitted={admitted} (research-restricted)")

if __name__ == "__main__":
    main()

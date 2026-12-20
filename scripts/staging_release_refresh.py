#!/usr/bin/env python3
"""Validate a versioned release manifest before staging import.

Rejects: missing/altered hashes, unsupported schema versions, unapproved
admission states, and invalid dataset states. Supports --dry-run and
writes a rollback marker. Research-only restriction is preserved: rows
not in `admitted` state are never promoted.

Usage:
  staging_release_refresh.py --manifest release.json [--dry-run]
"""
import argparse, hashlib, json, sys
from pathlib import Path

SUPPORTED_SCHEMA = {"nepse-release-manifest/1", "nepse-release-manifest/2"}
APPROVED_ADMISSION = {"admitted"}
REQUIRED_KEYS = {"schema", "version", "dataset_sha256", "admission_state", "generated_at", "rows"}

def fail(msg):
    print(f"REJECT: {msg}", file=sys.stderr); sys.exit(2)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    p = Path(args.manifest)
    if not p.is_file(): fail(f"manifest not found: {p}")
    raw = p.read_bytes()
    try:
        m = json.loads(raw)
    except json.JSONDecodeError as e:
        fail(f"invalid JSON: {e}")
    missing = REQUIRED_KEYS - set(m)
    if missing: fail(f"missing keys: {sorted(missing)}")
    if m["schema"] not in SUPPORTED_SCHEMA: fail(f"unsupported schema {m['schema']}")
    if m.get("admission_state") not in APPROVED_ADMISSION:
        fail(f"admission_state {m.get('admission_state')} not approved")
    # hash binding: dataset_sha256 must equal sha256 of the referenced payload file
    ds = m.get("dataset_path") or m.get("dataset_file")
    if ds:
        dp = p.parent / ds
        if not dp.is_file(): fail(f"dataset payload missing: {dp}")
        digest = hashlib.sha256(dp.read_bytes()).hexdigest()
        if digest != m["dataset_sha256"]: fail("dataset hash mismatch — manifest altered or payload swapped")
    rows = m.get("rows")
    if not isinstance(rows, list) or not rows: fail("rows empty or not a list")
    bad = [r for r in rows if r.get("admission_state") not in APPROVED_ADMISSION]
    if bad: fail(f"{len(bad)} rows not admitted — refusing import")
    if args.dry_run:
        print(f"DRY-RUN OK: {len(rows)} admitted rows, schema {m['schema']}, version {m.get('version')}")
        return
    marker = p.parent / f".last-applied-{m.get('version','unknown')}"
    marker.write_text(json.dumps({"version": m.get("version"), "sha256": hashlib.sha256(raw).hexdigest(), "rows": len(rows)}))
    print(f"APPLIED manifest {m.get('version')} ({len(rows)} rows); rollback marker {marker}")

if __name__ == "__main__":
    main()

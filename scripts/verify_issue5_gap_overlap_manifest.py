#!/usr/bin/env python3
"""Verify an Issue #5 gap-overlap report manifest without changing evidence."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

MANIFEST = "issue5_cross_source_gap_overlap.manifest.json"
EXPECTED = {
    "issue5_cross_source_gap_overlap.json",
    "issue5_cross_source_gap_pair_classification.csv",
    "issue5_cross_source_gap_top_symbols.csv",
    "issue5_cross_source_gap_top_dates.csv",
}


def verify(output_dir: Path) -> dict:
    manifest_path = output_dir / MANIFEST
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("report manifest is missing or is a symlink")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("manifest_version") != 1:
        raise ValueError("unsupported report manifest version")
    if manifest.get("gap_adjudication_complete") is not False:
        raise ValueError("manifest must keep gap adjudication incomplete")
    if manifest.get("canonical_or_training_promotion") is not False:
        raise ValueError("manifest must prohibit canonical/training promotion")
    entries = manifest.get("files")
    if not isinstance(entries, list):
        raise ValueError("manifest files must be a list")
    names = [entry.get("path") for entry in entries if isinstance(entry, dict)]
    if len(names) != len(entries) or len(names) != len(set(names)) or set(names) != EXPECTED:
        raise ValueError("manifest file set is incomplete, duplicated or unexpected")
    for entry in entries:
        name = entry["path"]
        if Path(name).name != name:
            raise ValueError(f"unsafe manifest path: {name!r}")
        path = output_dir / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"report file is missing or is a symlink: {name}")
        data = path.read_bytes()
        if len(data) != entry.get("size_bytes"):
            raise ValueError(f"report size mismatch: {name}")
        if hashlib.sha256(data).hexdigest() != entry.get("sha256"):
            raise ValueError(f"report SHA-256 mismatch: {name}")
    return {
        "verified": True,
        "manifest_version": 1,
        "verified_files": len(entries),
        "input_csv_sha256": manifest.get("input_csv_sha256"),
        "gap_adjudication_complete": False,
        "canonical_or_training_promotion": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.output_dir), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

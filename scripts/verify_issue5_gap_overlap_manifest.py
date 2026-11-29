#!/usr/bin/env python3
"""Verify an Issue #5 gap-overlap report manifest without changing evidence."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

MANIFEST = "issue5_cross_source_gap_overlap.manifest.json"
EXPECTED = {
    "issue5_cross_source_gap_overlap.json",
    "issue5_cross_source_gap_pair_classification.csv",
    "issue5_cross_source_gap_top_symbols.csv",
    "issue5_cross_source_gap_top_dates.csv",
}


REPORT_TYPE = "issue5_cross_source_gap_overlap_descriptive_only"


def _digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def verify(output_dir: Path, *, expected_input_sha256: str | None = None) -> dict:
    manifest_path = output_dir / MANIFEST
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("report manifest is missing or is a symlink")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
    if not isinstance(manifest, dict):
        raise ValueError("manifest must be an object")
    if type(manifest.get("manifest_version")) is not int or manifest["manifest_version"] != 1:
        raise ValueError("unsupported report manifest version")
    if manifest.get("gap_adjudication_complete") is not False:
        raise ValueError("manifest must keep gap adjudication incomplete")
    if manifest.get("canonical_or_training_promotion") is not False:
        raise ValueError("manifest must prohibit canonical/training promotion")
    if manifest.get("report_type") != REPORT_TYPE:
        raise ValueError("unexpected report type")
    input_digest = manifest.get("input_csv_sha256")
    if not _digest(input_digest):
        raise ValueError("invalid input SHA-256")
    if expected_input_sha256 is not None and (
        not _digest(expected_input_sha256) or input_digest != expected_input_sha256
    ):
        raise ValueError("input SHA-256 does not match trusted pin")
    entries = manifest.get("files")
    if not isinstance(entries, list):
        raise ValueError("manifest files must be a list")
    names = [entry.get("path") for entry in entries if isinstance(entry, dict) and isinstance(entry.get("path"), str)]
    if len(names) != len(entries) or len(names) != len(set(names)) or set(names) != EXPECTED:
        raise ValueError("manifest file set is incomplete, duplicated or unexpected")
    for entry in entries:
        name = entry["path"]
        if Path(name).name != name:
            raise ValueError(f"unsafe manifest path: {name!r}")
        path = output_dir / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"report file is missing or is a symlink: {name}")
        if type(entry.get("size_bytes")) is not int or entry["size_bytes"] < 0:
            raise ValueError(f"invalid report size: {name}")
        if not _digest(entry.get("sha256")):
            raise ValueError(f"invalid report digest: {name}")
        data = path.read_bytes()
        if len(data) != entry.get("size_bytes"):
            raise ValueError(f"report size mismatch: {name}")
        if hashlib.sha256(data).hexdigest() != entry.get("sha256"):
            raise ValueError(f"report SHA-256 mismatch: {name}")
        if name == "issue5_cross_source_gap_overlap.json":
            report = json.loads(data, object_pairs_hook=_unique_object)
            if not isinstance(report, dict) or report.get("report_type") != REPORT_TYPE:
                raise ValueError("unexpected JSON report type")
            if report.get("input_csv_sha256") != input_digest:
                raise ValueError("JSON report input digest mismatch")
            for flag in ("gap_adjudication_complete", "canonical_or_training_promotion", "raw_source_modified"):
                if report.get(flag) is not False:
                    raise ValueError(f"JSON report must prohibit {flag}")
    return {
        "verified": True,
        "manifest_version": 1,
        "verified_files": len(entries),
        "trusted_input_pin_checked": expected_input_sha256 is not None,
        "input_csv_sha256": manifest.get("input_csv_sha256"),
        "gap_adjudication_complete": False,
        "canonical_or_training_promotion": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--expected-input-sha256")
    args = parser.parse_args()
    print(json.dumps(verify(args.output_dir, expected_input_sha256=args.expected_input_sha256), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

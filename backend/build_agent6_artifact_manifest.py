#!/usr/bin/env python3
"""Build agent6_artifact_manifest.json for the Agent-6 market
intelligence consumer (A9-RT-02).

Scans an artifact directory containing the genuine producer CSVs
(``agent6_*_v3_*.csv`` + optional ``trading_calendar.csv``), computes
SHA-256 per file and emits a manifest carrying dataset pins plus
producer provenance, generation identity and schema version.

Usage:
    python3 build_agent6_artifact_manifest.py \
        --dir data/agent6_market_intelligence \
        --producer-commit <sha> --producer-branch <branch> \
        [--out agent6_artifact_manifest.json]

Read-only against inputs; writes only the manifest (atomic tmp+replace).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

DATASET_FILES = {
    "breadth": "agent6_breadth_intelligence_v3_2026-12-01.csv",
    "regime": "agent6_market_regime_v3_2026-12-01.csv",
    "risk_dashboard": "agent6_market_risk_dashboard_v3_2026-12-01.csv",
    "exposure_rules": "agent6_market_exposure_rules_v3_2026-12-01.csv",
    "sector_rotation":
        "agent6_sector_rotation_intelligence_v3_2026-12-01.csv",
}
OPTIONAL_FILES = {"trading_calendar": "trading_calendar.csv"}
SCHEMA_VERSION = "agent6-market-intelligence-artifacts/1.0.0"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_manifest(root: Path, producer_commit: str,
                   producer_branch: str, generated_at: str | None = None
                   ) -> dict:
    root = Path(root)
    datasets = {}
    missing = []
    for name, filename in {**DATASET_FILES, **OPTIONAL_FILES}.items():
        path = root / filename
        if not path.is_file():
            if name in DATASET_FILES:
                missing.append(filename)
            continue
        datasets[name] = {"path": filename,
                          "sha256": sha256_file(path)}
    if missing:
        raise SystemExit(f"missing required producer artifacts: {missing}")
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": generated_at or datetime.now(
            timezone.utc).isoformat(),
        "producer": {
            "repo": "nepse-master-data",
            "branch": producer_branch,
            "commit": producer_commit,
            "engine_commit": "96265d39e1b5f0f2638eab070183739697d2b453",
        },
        "data_class": "research_candidate",
        "admitted_records": 0,
        "certified": False,
        "production_promotion_allowed": False,
        "datasets": datasets,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dir", required=True, type=Path)
    ap.add_argument("--producer-commit", required=True)
    ap.add_argument("--producer-branch", required=True)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    manifest = build_manifest(args.dir, args.producer_commit,
                              args.producer_branch)
    out = args.out or (args.dir / "agent6_artifact_manifest.json")
    out = Path(out)
    payload = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    fd, tmp = tempfile.mkstemp(dir=str(out.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(payload)
        os.replace(tmp, out)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    print(f"wrote {out} ({len(manifest['datasets'])} datasets)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

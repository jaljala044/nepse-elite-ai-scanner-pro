#!/usr/bin/env python3
"""Publish a new restricted-only successor; never activate a runtime database."""
import argparse
import json
import os
from pathlib import Path
import tempfile

from install_t04_restricted import publication_lock, publish_directory, require, importer
from qualify_t04_chukul_restricted import qualify, POLICY_SHA, OVERLAY_SHA, LEDGER_SHA, CORRECTIONS_SHA, PROVENANCE_SHA

RELEASE = "t04-restricted-successor-2026-12-15-v2"
DATABASE = "restricted_candidates.duckdb"
RECEIPT = "installation-receipt.json"


def sync(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def install(evidence, ledger, output_parent):
    parent = Path(output_parent).resolve(strict=True)
    require(parent.is_dir(), "Output parent must be an existing directory")
    destination = parent / RELEASE
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    with tempfile.TemporaryDirectory(prefix=".t04-v2-", dir=parent) as directory:
        stage = Path(directory) / "complete-release"
        stage.mkdir(mode=0o700)
        target = stage / DATABASE
        receipt = qualify(Path(evidence), Path(ledger), staged_database=target)
        require(receipt["combined_readback"] == 1634 and receipt["combined_rollback_verified"]
                and receipt["certified"] == receipt["admitted"] == 0, "Qualification incomplete")
        reopened = importer.integrity_report(target, expected_rows=1634)
        require(reopened["ok"] and not importer.admitted_candidates(target), "Reopen failed")
        receipt.update(mode="RESTRICTED_STAGING_ONLY", database=DATABASE,
                       release=RELEASE, database_sha256=importer.sha256_file(target),
                       policy_sha256=POLICY_SHA, owner_overlay_sha256=OVERLAY_SHA,
                       ledger_sha256=LEDGER_SHA, corrections_sha256=CORRECTIONS_SHA,
                       provenance_sha256=PROVENANCE_SHA, reopened=True)
        with (stage / RECEIPT).open("x", encoding="utf-8") as writer:
            json.dump(receipt, writer, indent=2)
            writer.write("\n")
            writer.flush()
            os.fsync(writer.fileno())
        sync(target)
        sync(stage)
        with publication_lock(destination):
            if destination.exists() or destination.is_symlink():
                raise FileExistsError(destination)
            sync(parent)
            publish_directory(stage, destination)
            sync(parent)
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("output_parent", type=Path)
    args = parser.parse_args()
    print(json.dumps(install(args.evidence, args.ledger, args.output_parent), indent=2))

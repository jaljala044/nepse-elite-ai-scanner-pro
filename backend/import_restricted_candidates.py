#!/usr/bin/env python3
"""Import Agent 9 restricted candidates into an isolated staging database.

Rows are always stored NOT_ADMITTED/certified=FALSE. This command cannot
certify, admit, merge or deploy anything, and it never writes to the production
API database.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.restricted_candidate_ingestion import (
    import_restricted_candidates,
    integrity_report,
    load_handover,
    load_receipt,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--handover", type=Path, required=True)
    parser.add_argument("--database", type=Path, required=True,
                        help="restricted staging DuckDB target (separate from production)")
    parser.add_argument("--receipt", type=Path, default=None)
    parser.add_argument("--report-json", type=Path, default=None)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()

    handover = load_handover(args.handover)
    receipt = load_receipt(args.receipt, handover) if args.receipt else None
    lineage_digest = receipt["source_sha256"] if receipt else handover["source_sha256"]
    if args.verify_only:
        report = integrity_report(
            args.database,
            expected_source_database_sha256=handover["source_sha256"],
            expected_source_sha256=lineage_digest,
            expected_rows=handover["records"],
            table=handover["table"],
        )
    else:
        report = import_restricted_candidates(
            handover["source_database"],
            args.database,
            expected_source_database_sha256=handover["source_sha256"],
            expected_source_sha256=lineage_digest,
            expected_rows=handover["records"],
            table=handover["table"],
        )
        report["integrity"] = integrity_report(
            args.database,
            expected_source_database_sha256=handover["source_sha256"],
            expected_source_sha256=lineage_digest,
            expected_rows=handover["records"],
            table=handover["table"],
        )
    if receipt:
        report["receipt"] = {
            "upstream_source_sha256": receipt["source_sha256"],
            "database_sha256": receipt["database_sha256"],
            "rows": receipt["rows"],
            "distinct": receipt["distinct"],
            "upstream_artifact_rehashed": False,
        }
    encoded = json.dumps(report, indent=2)
    print(encoded)
    if args.report_json:
        args.report_json.parent.mkdir(parents=True, exist_ok=True)
        args.report_json.write_text(encoded + "\n", encoding="utf-8")
    return 0 if report.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())

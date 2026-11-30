#!/usr/bin/env python3
"""Create a review-required training scope proposal from verified report JSON."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.training_scope_manifest import build_training_scope_proposal


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope-id", required=True)
    parser.add_argument("--as-of", required=True, help="Timezone-aware ISO-8601 cutoff")
    parser.add_argument("--session-reports", required=True, type=Path)
    parser.add_argument("--provenance-reports", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    sessions = json.loads(args.session_reports.read_text(encoding="utf-8"))
    provenance = json.loads(args.provenance_reports.read_text(encoding="utf-8"))
    proposal = build_training_scope_proposal(
        scope_id=args.scope_id, as_of=args.as_of,
        session_reports=sessions, provenance_reports=provenance)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(proposal, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "scope_sha256": proposal["scope_sha256"],
        "session_count": len(proposal["expected_session_dates"]),
        "source_record_count": len(proposal["expected_source_record_ids"]),
        "review_status": proposal["review_status"],
        "output": str(args.output),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

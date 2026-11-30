#!/usr/bin/env python3
"""Sign a reviewed training scope proposal with the configured reviewer key."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from app.training_scope_manifest import approve_training_scope


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proposal", required=True, type=Path)
    parser.add_argument("--reviewer-id", required=True)
    parser.add_argument("--reviewed-at", required=True, help="Timezone-aware ISO-8601 review time")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    key = os.environ.get("NEPSE_TRAINING_SCOPE_REVIEW_HMAC_KEY")
    if not key:
        parser.error("NEPSE_TRAINING_SCOPE_REVIEW_HMAC_KEY must be set in the protected environment")
    proposal = json.loads(args.proposal.read_text(encoding="utf-8"))
    approved = approve_training_scope(
        proposal, reviewer_id=args.reviewer_id, reviewed_at=args.reviewed_at, hmac_key=key)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(approved, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "scope_sha256": approved["scope_sha256"],
        "review_status": approved["review_status"],
        "reviewer_id": args.reviewer_id,
        "output": str(args.output),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Evaluate an immutable request using trusted review exports and a reviewer policy."""
import argparse
from datetime import datetime
import json
from pathlib import Path

from app.evidence_admission_review import EvidenceReview, independent_review_status


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--reviews", type=Path, required=True)
    parser.add_argument("--as-of", type=datetime.fromisoformat, required=True)
    args = parser.parse_args()
    request = args.request.read_bytes()
    target = json.loads(request)
    policy = json.loads(args.policy.read_bytes())
    if policy["repository"] != target["repository"]:
        parser.error("the trusted reviewer policy must cover the target repository")
    for ids in (target["contributors"], policy["authorized_reviewers"]):
        if not isinstance(ids, list) or any(not isinstance(item, str) or not item.strip() for item in ids):
            parser.error("identity lists must contain nonempty stable actor IDs")
    records = json.loads(args.reviews.read_bytes())
    reviews = (
        EvidenceReview(**(record | {"submitted_at": datetime.fromisoformat(record["submitted_at"])}))
        for record in records
    )
    status = independent_review_status(
        request,
        repository=target["repository"],
        commit=target["commit"],
        submitted_at=datetime.fromisoformat(target["submitted_at"]),
        as_of=args.as_of,
        contributors=target["contributors"],
        authorized_reviewers=policy["authorized_reviewers"],
        reviews=reviews,
    )
    print(json.dumps({"status": status, "canonical_admission_applied": False}))
    return 0 if status == "INDEPENDENT_REVIEW_PRESENT" else 2


if __name__ == "__main__":
    raise SystemExit(main())

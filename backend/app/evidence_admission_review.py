"""Check a frozen evidence request against trusted, externally verified reviews.

Callers supply the reviewer allowlist and review records from an authenticated
review system. This module does not authenticate the supplied records, mutate
canonical data, or substitute a review for the project's other release gates.
"""
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import datetime
import hashlib
import re


@dataclass(frozen=True)
class EvidenceReview:
    review_id: str
    reviewer_id: str
    repository: str
    commit: str
    request_sha256: str
    decision: str
    submitted_at: datetime


def independent_review_status(
    request: bytes,
    *,
    repository: str,
    commit: str,
    submitted_at: datetime,
    as_of: datetime,
    contributors: Collection[str],
    authorized_reviewers: Collection[str],
    reviews: Iterable[EvidenceReview],
) -> str:
    """Return review status for one exact request and commit at the cutoff."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("an exact commit SHA is required")
    if submitted_at.utcoffset() is None or as_of.utcoffset() is None:
        raise ValueError("review windows require timezone-aware timestamps")
    if not request or not repository or submitted_at > as_of or not contributors:
        raise ValueError("request, repository, contributors and valid review window are required")

    digest = hashlib.sha256(request).hexdigest()
    eligible = set(authorized_reviewers).difference(contributors)
    latest: dict[str, tuple[datetime, set[str]]] = {}
    seen: dict[str, EvidenceReview] = {}
    for review in reviews:
        if (
            review.reviewer_id not in eligible
            or review.repository != repository
            or review.commit != commit
            or review.request_sha256 != digest
        ):
            continue
        if not review.review_id or review.submitted_at.utcoffset() is None:
            raise ValueError("review records require a stable ID and timezone-aware timestamp")
        if not submitted_at <= review.submitted_at <= as_of:
            continue
        if review.decision not in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}:
            raise ValueError("unrecognized review decision")
        previous = seen.setdefault(review.review_id, review)
        if previous != review:
            raise ValueError("conflicting records for the same review ID")
        existing = latest.get(review.reviewer_id)
        if existing is None or review.submitted_at > existing[0]:
            latest[review.reviewer_id] = (review.submitted_at, {review.decision})
        elif review.submitted_at == existing[0]:
            existing[1].add(review.decision)

    if any(len(decisions) != 1 or "CHANGES_REQUESTED" in decisions
           for _, decisions in latest.values()):
        return "BLOCKED_BY_REVIEW"
    if any("APPROVED" in decisions for _, decisions in latest.values()):
        return "INDEPENDENT_REVIEW_PRESENT"
    return "PENDING_INDEPENDENT_REVIEW"

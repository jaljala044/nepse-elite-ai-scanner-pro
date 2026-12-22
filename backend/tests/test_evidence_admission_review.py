from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import unittest

from app.evidence_admission_review import EvidenceReview, independent_review_status


class IndependentEvidenceReviewTests(unittest.TestCase):
    start = datetime(2026, 11, 29, tzinfo=timezone.utc)
    end = start + timedelta(hours=2)
    request = b'{"scope":"historical evidence only"}'
    repo = "example/nepse"
    commit = "1" * 40
    approval = EvidenceReview("review-1", "reviewer", repo, commit,
                              hashlib.sha256(request).hexdigest(), "APPROVED",
                              start + timedelta(hours=1))

    def check(self, *reviews):
        return independent_review_status(
            self.request, repository=self.repo, commit=self.commit,
            submitted_at=self.start, as_of=self.end, contributors={"author"},
            authorized_reviewers={"author", "reviewer", "second"}, reviews=reviews,
        )

    def test_exact_independent_approval(self):
        self.assertEqual(self.check(self.approval), "INDEPENDENT_REVIEW_PRESENT")

    def test_wrong_target_untrusted_and_outside_review_window_are_ignored(self):
        for changes in (
            {"reviewer_id": "author"}, {"reviewer_id": "stranger"},
            {"repository": "other/nepse"}, {"commit": "2" * 40},
            {"request_sha256": "0" * 64},
            {"submitted_at": self.end + timedelta(seconds=1)},
            {"submitted_at": self.start - timedelta(seconds=1)},
        ):
            with self.subTest(changes=changes):
                self.assertEqual(self.check(replace(self.approval, **changes)),
                                 "PENDING_INDEPENDENT_REVIEW")

    def test_dismissal_revokes_positive_review(self):
        dismissal = replace(self.approval, review_id="revoke", decision="DISMISSED",
                            submitted_at=self.end)
        self.assertEqual(self.check(dismissal, self.approval), "PENDING_INDEPENDENT_REVIEW")

    def test_other_reviewer_changes_and_same_timestamp_disagreement_block(self):
        changes = replace(self.approval, review_id="changes", decision="CHANGES_REQUESTED")
        self.assertEqual(self.check(self.approval, changes), "BLOCKED_BY_REVIEW")
        self.assertEqual(self.check(self.approval, replace(changes, reviewer_id="second")),
                         "BLOCKED_BY_REVIEW")

    def test_conflicting_same_id_is_rejected(self):
        with self.assertRaises(ValueError):
            self.check(self.approval, replace(self.approval, decision="DISMISSED"))

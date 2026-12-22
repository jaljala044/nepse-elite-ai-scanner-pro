import csv
import json
from datetime import date, datetime, time, timezone
from pathlib import Path
import unittest


class P01EvidenceMetadataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[2]
        cls.evidence_dir = cls.root / "docs/p01-recovery-20261130"
        cls.coverage = json.loads(
            (cls.evidence_dir / "session_evidence_coverage.json").read_text(encoding="utf-8")
        )

    def test_baseline_and_evidence_cutoffs_are_distinct(self):
        self.assertEqual(self.coverage["baseline_as_of"], "2026-11-27")
        self.assertEqual(self.coverage["evidence_as_of"], "2026-11-30")
        self.assertNotIn("as_of", self.coverage)

    def test_candidate_retrievals_do_not_exceed_evidence_cutoff(self):
        cutoff = datetime.combine(
            date.fromisoformat(self.coverage["evidence_as_of"]),
            time.max,
            tzinfo=timezone.utc,
        )
        with (self.evidence_dir / "session_candidates.csv").open(
            newline="", encoding="utf-8"
        ) as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), self.coverage["new_dated_report_candidates"])
        for row in rows:
            with self.subTest(candidate=row["date"]):
                retrieved = datetime.fromisoformat(row["retrieved_utc"])
                self.assertIsNotNone(retrieved.utcoffset())
                self.assertLessEqual(retrieved.astimezone(timezone.utc), cutoff)
                self.assertEqual(row["status"], "DATED_OPEN_CANDIDATE")
                self.assertEqual(row["canonical_approved"], "False")

    def test_external_pdf_is_not_misrepresented_as_bundled_or_verified_here(self):
        capture = json.loads(
            (self.evidence_dir / "session_source_capture.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            capture["artifact_status"],
            "externally_retrievable_raw_pdf_not_in_repository_or_supplied_evidence_zip",
        )
        self.assertEqual(
            capture["hash_verification_status"],
            "reported_by_contributor_not_independently_recomputed_in_this_review",
        )
        self.assertEqual(capture["source_use_rights"], "unverified")


if __name__ == "__main__":
    unittest.main()

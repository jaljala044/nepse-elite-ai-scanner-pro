import unittest

from scripts.project_file_completion_register import DEFAULTS, build_rows, classify


class CompletionRegisterTests(unittest.TestCase):
    def test_categories(self):
        self.assertEqual(classify("backend/app/main.py"), "source_code")
        self.assertEqual(classify("backend/tests/test_main.py"), "test")
        self.assertEqual(classify("data/reference/sample.csv"), "data_or_evidence")
        self.assertEqual(classify("docs/ROADMAP.md"), "documentation")

    def test_new_files_are_unassessed(self):
        row = build_rows(["backend/new_module.py"], {})[0]
        self.assertEqual(row["implementation_status"], "UNASSESSED")
        self.assertEqual(row["acceptance_status"], "UNASSESSED")
        self.assertEqual(row["test_status"], "NOT_REVIEWED")

    def test_reviewed_fields_are_preserved(self):
        old = {"backend/app/main.py": {
            **DEFAULTS, "path": "backend/app/main.py",
            "implementation_status": "PARTIAL",
            "evidence_reference": "docs/review.md",
            "reviewed_at": "2026-11-29",
        }}
        row = build_rows(["backend/app/main.py"], old)[0]
        self.assertEqual(row["implementation_status"], "PARTIAL")
        self.assertEqual(row["evidence_reference"], "docs/review.md")
        self.assertEqual(row["reviewed_at"], "2026-11-29")

    def test_duplicate_paths_are_deduplicated(self):
        self.assertEqual(len(build_rows(["a.py", "a.py"], {})), 1)


if __name__ == "__main__":
    unittest.main()

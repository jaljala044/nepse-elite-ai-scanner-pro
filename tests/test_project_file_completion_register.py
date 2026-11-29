import csv
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.project_file_completion_register import (
    DEFAULTS, build_rows, classify, generate, load_existing,
)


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


    def test_existing_register_rejects_duplicate_paths(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "register.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=[
                    "path", "category", "implementation_status", "test_status",
                    "acceptance_status", "priority", "evidence_reference",
                    "remaining_work", "reviewed_at",
                ])
                writer.writeheader()
                writer.writerow({"path": "a.py"})
                writer.writerow({"path": "a.py"})
            with self.assertRaisesRegex(ValueError, "duplicate path"):
                load_existing(path)

    def test_existing_register_rejects_wrong_schema(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "register.csv"
            path.write_text("path,status\\na.py,DONE\\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "header"):
                load_existing(path)

    def test_existing_register_rejects_blank_path(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "register.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=[
                    "path", "category", "implementation_status", "test_status",
                    "acceptance_status", "priority", "evidence_reference",
                    "remaining_work", "reviewed_at",
                ])
                writer.writeheader()
                writer.writerow({"path": ""})
            with self.assertRaisesRegex(ValueError, "blank path"):
                load_existing(path)


    def test_generator_refuses_symlink_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "tracked.py"
            source.write_text("# tracked\\n", encoding="utf-8")
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(["git", "-C", str(root), "add", "tracked.py"], check=True)
            target = root / "protected.csv"
            target.write_text("do not overwrite\\n", encoding="utf-8")
            output = root / "register.csv"
            output.symlink_to(target)
            with self.assertRaisesRegex(ValueError, "symlink"):
                generate(root, output)
            self.assertEqual(target.read_text(encoding="utf-8"), "do not overwrite\\n")

    def test_generator_writes_only_git_tracked_paths(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "src" / "module.py"
            source.parent.mkdir()
            source.write_text("# tracked\\n", encoding="utf-8")
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(
                ["git", "-C", str(root), "config", "user.email", "test@example.invalid"],
                check=True,
            )
            subprocess.run(
                ["git", "-C", str(root), "config", "user.name", "Register Test"],
                check=True,
            )
            subprocess.run(["git", "-C", str(root), "add", "src/module.py"], check=True)
            subprocess.run(
                ["git", "-C", str(root), "commit", "-qm", "fixture"], check=True
            )

            output = root / "register.csv"
            self.assertEqual(generate(root, output), 1)
            with output.open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))

            self.assertEqual([row["path"] for row in rows], ["src/module.py"])
            self.assertEqual(rows[0]["implementation_status"], "UNASSESSED")
            self.assertEqual(rows[0]["acceptance_status"], "UNASSESSED")


if __name__ == "__main__":
    unittest.main()

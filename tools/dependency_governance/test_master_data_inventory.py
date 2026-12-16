import tempfile
import unittest
from pathlib import Path

from inventory_master_data import inventory


class MasterDataInventoryTests(unittest.TestCase):
    def test_inventory_is_deterministic_and_hashes_sources(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            (root/"a.py").write_text("import json\\nimport external_demo\\n")
            (root/"nested").mkdir()
            (root/"nested"/"b.py").write_text("from pathlib import Path\\n")
            (root/"requirements.txt").write_text("demo==1\\n")
            a=inventory(root,"a"*40)
            b=inventory(root,"a"*40)
            self.assertEqual(a,b)
            self.assertEqual(a["python_file_count"],2)
            self.assertEqual(a["dependency_manifests"],["requirements.txt"])
            self.assertEqual(len(a["python_files"][0]["sha256"]),64)
            self.assertIn("external_demo",a["external_or_unresolved_imports"])

    def test_inventory_records_parse_errors_without_executing_code(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            (root/"bad.py").write_text("def broken(:\\n    pass\\n")
            result=inventory(root,"b"*40)
            self.assertEqual(result["python_file_count"],1)
            self.assertEqual([x["path"] for x in result["parse_errors"]],["bad.py"])


if __name__ == "__main__":
    unittest.main()

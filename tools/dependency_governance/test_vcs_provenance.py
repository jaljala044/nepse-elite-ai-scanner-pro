import tempfile
import unittest
from pathlib import Path

from verify_vcs_provenance import verify


COMMIT="edbdfcff33afe0b6711639a0a56cbce0d32ea9fb"
LINE=f"nepse-shared-validation @ git+https://github.com/jaljala044/nepse-smc-data.git@{COMMIT}"


class VcsProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        (self.root/"pyproject.toml").write_text(
            '[project]\\nname = "nepse-shared-validation"\\n'
            'version = "0.1.0"\\n'
            'license = { text = "Proprietary project component" }\\n')
        self.lock=self.root/"requirements-lock.txt"
        self.lock.write_text(LINE+"\\n")

    def test_exact_commit_and_source_metadata_pass(self):
        result=verify(self.lock,self.root,COMMIT)
        self.assertEqual(result["verification"],"PASS")
        self.assertEqual(result["commit"],COMMIT)
        self.assertEqual(result["license_status"],
                         "PROPRIETARY_METADATA_NO_LICENSE_FILE")

    def test_branch_or_tag_reference_is_rejected(self):
        self.lock.write_text(LINE.rsplit("@",1)[0]+"@main\\n")
        with self.assertRaises(ValueError):
            verify(self.lock,self.root,COMMIT)

    def test_wrong_commit_is_rejected(self):
        with self.assertRaises(ValueError):
            verify(self.lock,self.root,"0"*40)

    def test_wrong_package_metadata_is_rejected(self):
        (self.root/"pyproject.toml").write_text(
            '[project]\\nname = "other"\\nversion = "0.1.0"\\n')
        with self.assertRaises(ValueError):
            verify(self.lock,self.root,COMMIT)


if __name__ == "__main__":
    unittest.main()

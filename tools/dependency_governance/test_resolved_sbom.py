import json
import unittest
from pathlib import Path
from resolved_sbom import build

class ResolvedSBOMTests(unittest.TestCase):
    def setUp(self):
        self.evidence=json.loads(Path("docs/dependency-governance/resolved-metadata-ci.json").read_text())
    def test_scopes(self):
        for scope,count in (("python",39),("api",121),("backend",121),("research",121)):
            a=build(self.evidence,scope)
            self.assertEqual(len(a["components"]),count)
            self.assertEqual(a,build(self.evidence,scope))
            self.assertEqual(a["compositions"],[{"aggregate":"incomplete"}])
    def test_duplicate_rejected(self):
        self.evidence["python"]["python"].append(self.evidence["python"]["python"][0])
        with self.assertRaises(ValueError): build(self.evidence,"python")
    def test_unknown_license_preserved(self):
        a=build(self.evidence,"python")
        duck=next(c for c in a["components"] if c["name"]=="duckdb")
        self.assertIn({"name":"nepse:license-evidence","value":"UNKNOWN"},duck["properties"])

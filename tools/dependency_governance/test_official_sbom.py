import json
import tempfile
import unittest
from pathlib import Path
from validate_official_sbom import validate


class OfficialSbomVersionTests(unittest.TestCase):
    def test_rejects_non_1_5_before_schema_loading(self):
        with tempfile.TemporaryDirectory() as td:
            bom=Path(td)/"bom.json"
            bom.write_text(json.dumps({"bomFormat":"CycloneDX","specVersion":"9.9"}))
            with self.assertRaisesRegex(ValueError,"specVersion"):
                validate(bom,Path(td)/"missing-schema")


if __name__=="__main__":
    unittest.main()

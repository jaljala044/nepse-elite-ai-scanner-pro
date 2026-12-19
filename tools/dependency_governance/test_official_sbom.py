import json
import tempfile
import unittest
from pathlib import Path
from validate_official_sbom import validate
from unittest.mock import patch
import hashlib
import validate_official_sbom as module


class OfficialSbomVersionTests(unittest.TestCase):
    def test_rejects_non_1_5_before_schema_loading(self):
        with tempfile.TemporaryDirectory() as td:
            bom=Path(td)/"bom.json"
            bom.write_text(json.dumps({"bomFormat":"CycloneDX","specVersion":"9.9"}))
            with self.assertRaisesRegex(ValueError,"specVersion"):
                validate(bom,Path(td)/"missing-schema")

    def test_validates_bom_not_last_loaded_schema_document(self):
        schema = {"$id": "https://example.invalid/schema", "type": "object"}
        raw = json.dumps(schema).encode()
        blob_sha = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        class RegistryStub:
            def with_resource(self, uri, resource):
                return self
        class ResourceStub:
            @staticmethod
            def from_contents(document):
                return document
        class ValidatorStub:
            def __init__(self, schema_arg, registry=None):
                self.schema = schema_arg
            @staticmethod
            def check_schema(schema_arg):
                return None
            def validate(self, instance):
                if instance.get("bomFormat") != "CycloneDX":
                    raise AssertionError("validator received schema JSON instead of BOM")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bom = root / "bom.json"
            bom.write_text(json.dumps({"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1}))
            (root / "bom-1.5.schema.json").write_bytes(raw)
            with patch.object(module, "SCHEMAS", {"bom-1.5.schema.json": blob_sha}), \
                 patch.object(module, "Registry", RegistryStub), \
                 patch.object(module, "Resource", ResourceStub), \
                 patch.object(module, "Draft7Validator", ValidatorStub):
                self.assertEqual(validate(bom, root)["validation"], "PASS")


if __name__=="__main__":
    unittest.main()

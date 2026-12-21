import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import validate_schemas as validator


class RecursiveSchemaValidationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.schema_path = self.root / "schema.json"
        self.fixture_path = self.root / "fixture.json"

    def tearDown(self):
        self.tmp.cleanup()

    def validate(self, schema, fixture):
        self.schema_path.write_text(json.dumps(schema))
        self.fixture_path.write_text(json.dumps(fixture))
        return validator.validate_schema(self.schema_path, self.fixture_path)

    def test_nested_string_length_and_pattern_are_enforced(self):
        schema = {
            "type": "object",
            "required": ["source_provenance"],
            "properties": {
                "source_provenance": {
                    "type": "object", "required": ["source_payload_sha256"],
                    "properties": {
                        "source_payload_sha256": {
                            "type": "string", "minLength": 64,
                            "maxLength": 64, "pattern": "^[0-9a-f]{64}$"
                        }
                    }
                }
            }
        }
        result = self.validate(schema, {
            "source_provenance": {"source_payload_sha256": "a" * 66}
        })
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(any("maxLength" in e or "pattern" in e
                            for e in result["errors"]))

    def test_const_minimum_and_array_items_are_enforced(self):
        schema = {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "const": "ohlcv"},
                "count": {"type": "integer", "minimum": 1},
                "prices": {"type": "array", "items": {
                    "type": "number", "minimum": 0
                }}
            }
        }
        result = self.validate(schema, {
            "kind": "other", "count": 0, "prices": [10, -1]
        })
        self.assertEqual(result["status"], "FAIL")
        joined = " ".join(result["errors"])
        self.assertIn("const", joined)
        self.assertIn("minimum", joined)

    def test_interval_session_sentinel_remains_supported(self):
        result = self.validate(
            {"type": "object", "properties": {
                "interval_minutes": {"type": "integer"}},
             "required": ["interval_minutes"]},
            {"interval_minutes": "SESSION"})
        self.assertEqual(result["status"], "PASS")

    def test_malformed_fixture_is_error(self):
        self.schema_path.write_text(json.dumps({"type": "object"}))
        self.fixture_path.write_text("{")
        result = validator.validate_schema(self.schema_path, self.fixture_path)
        self.assertEqual(result["status"], "ERROR")

    def test_main_fails_when_any_fixture_is_malformed(self):
        schemas = self.root / "schemas"
        fixtures = schemas / "fixtures"
        fixtures.mkdir(parents=True)
        pairs = [
            ("security-master-v1", "security-master-fixture.json"),
            ("historical-ohlcv-v1", "historical-ohlcv-fixture.json"),
            ("intraday-candles-v1", "intraday-candles-fixture.json"),
            ("broker-aggregates-v1", "broker-aggregates-fixture.json"),
            ("sector-index-v1", "sector-index-fixture.json"),
            ("corporate-action-restrictions-v1", "corporate-action-restrictions-fixture.json"),
            ("turnover-extensions-v1", "turnover-extensions-fixture.json"),
            ("certification-eligibility-v1", "certification-eligibility-fixture.json"),
        ]
        for name, fixture in pairs:
            (schemas / f"{name}.schema.json").write_text(
                json.dumps({"type": "object"}))
            (fixtures / fixture).write_text("{")
        with patch.object(validator, "SCHEMAS_DIR", schemas), \
             patch.object(validator, "FIXTURES_DIR", fixtures):
            self.assertEqual(validator.main(), 1)


if __name__ == "__main__":
    unittest.main()

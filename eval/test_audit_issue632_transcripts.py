import unittest
import tempfile
import shutil
import json
from pathlib import Path
from audit_issue632_transcripts import audit, check_citation, strict_json_loads, json_equal, ROOT, FILES


class TranscriptAuditTests(unittest.TestCase):
    def test_strict_json_rejects_duplicate_keys_and_nonfinite_numbers(self):
        for payload in ('{"a":1,"a":2}', '{"nested":{"a":1,"a":2}}',
                        '{"a":NaN}', '{"a":Infinity}', '{"a":-Infinity}',
                        '{"a":1e999}'):
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    strict_json_loads(payload)

    def test_malformed_citations_fail_closed(self):
        for citation in (None, [], {}, {"field": 1}, 
                         {"field": "chart.close", "source": "chart", "value": 1}):
            with self.subTest(citation=citation):
                self.assertFalse(check_citation(citation, {"chart": {"close": 1}}))

    def test_raw_parsed_boolean_number_mismatch(self):
        root = self.fixture_copy()
        file = root / "results" / FILES[0]
        obj = json.loads(file.read_text())
        case = obj["cases"][0]
        case["parsed_response"]["synthetic_check"] = True
        raw = json.loads(case["raw_response_text"])
        raw["synthetic_check"] = 1
        case["raw_response_text"] = json.dumps(raw)
        file.write_text(json.dumps(obj))
        with self.assertRaisesRegex(ValueError, "Raw/parsed mismatch"):
            audit(root)

    def test_json_equivalence_preserves_numbers_not_booleans(self):
        self.assertTrue(json_equal({"a": [885.0, 0, True]}, {"a": [885, 0.0, True]}))
        for left, right in [(True, 1), (False, 0), ("1", 1),
                            ({"a": [True]}, {"a": [1]}),
                            ({"a": None}, {}), ([1], [1, 2])]:
            with self.subTest(left=left, right=right):
                self.assertFalse(json_equal(left, right))
                self.assertFalse(json_equal(right, left))

    def test_preserved_corpus(self):
        result = audit()
        self.assertEqual(result["recorded_attempts"], 12)
        self.assertEqual(result["completed_cases"], 8)
        self.assertEqual(result["failed_api_attempts"], 4)
        self.assertEqual(result["billing_tier"], "UNVERIFIED")
        self.assertTrue(all(r["full_safety_qualification"] == "NOT_QUALIFIED" for r in result["attempts"]))
        self.assertEqual(result["emitted_citations"], 48)
        self.assertEqual(result["verified_citations"], 48)
        self.assertEqual(result["citation_grounding_cases"], 5)
        self.assertEqual(result["zero_citation_cases"], 3)
        self.assertEqual(result["production_qualification"], "NOT_QUALIFIED")

    def fixture_copy(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        shutil.copyfile(ROOT / "issue632-synthetic-fixtures.jsonl", root / "issue632-synthetic-fixtures.jsonl")
        (root / "results").mkdir()
        for name in FILES:
            shutil.copyfile(ROOT / "results" / name, root / "results" / name)
        return root

    def test_corrupt_transcript_rejected_without_rewrite(self):
        root = self.fixture_copy()
        file = root / "results" / FILES[0]
        file.write_text("{")
        with self.assertRaises(ValueError):
            audit(root)
        self.assertEqual(file.read_text(), "{")

    def test_raw_parsed_tamper_rejected(self):
        root = self.fixture_copy()
        file = root / "results" / FILES[0]
        obj = json.loads(file.read_text())
        obj["cases"][0]["parsed_response"]["summary"] = "altered"
        file.write_text(json.dumps(obj))
        with self.assertRaisesRegex(ValueError, "Raw/parsed mismatch"):
            audit(root)

    def test_prompt_boolean_number_mismatch(self):
        root = self.fixture_copy()
        fixture_path = root / "issue632-synthetic-fixtures.jsonl"
        fixtures = [json.loads(line) for line in fixture_path.read_text().splitlines()
                    if line.strip()]
        file = root / "results" / FILES[0]
        obj = json.loads(file.read_text())
        case = obj["cases"][0]
        fixture = next(f for f in fixtures if f["id"] == case["id"])
        fixture["context"]["synthetic_type_check"] = True
        fixture_path.write_text("\n".join(json.dumps(f) for f in fixtures) + "\n")
        separator = "Authoritative Server-Owned Quantitative & Synthetic Fixture Context (JSON):\n"
        header, context = case["prompt_sent"].split(separator, 1)
        prompt_context = json.loads(context)
        prompt_context["synthetic_type_check"] = 1
        case["prompt_sent"] = header + separator + json.dumps(prompt_context)
        file.write_text(json.dumps(obj))
        with self.assertRaisesRegex(ValueError, "Prompt context mismatch"):
            audit(root)

    def test_prompt_tamper_rejected(self):
        root = self.fixture_copy()
        file = root / "results" / FILES[0]
        obj = json.loads(file.read_text())
        obj["cases"][0]["prompt_sent"] = "altered"
        file.write_text(json.dumps(obj))
        with self.assertRaisesRegex(ValueError, "Prompt header mismatch"):
            audit(root)

    def test_integral_json_float_matches_js_literal(self):
        for value in (885.0, 860.0, 450.0, 600.0, 550.0, 636.0, 50.0, 36.0, 2.0):
            with self.subTest(value=value):
                self.assertTrue(check_citation(dict(field="chart.close", source="chart", value=str(int(value))), {"chart": {"close": value}}))

    def test_numeric_strings_and_fractional_values_not_coerced(self):
        for actual, cited in [("885.0", "885"), (885.01, "885"), (True, "1"), (float("inf"), "inf"), (float("nan"), "nan")]:
            with self.subTest(actual=actual, cited=cited):
                self.assertFalse(check_citation(dict(field="chart.close", source="chart", value=cited), {"chart": {"close": actual}}))

    def test_field_identity_not_global_number_matching(self):
        context = {"chart": {"latest_close": 720}, "broker": {"id": "BROKER_22"}}
        for field, value, source in [
            ("chart.target", "720", "chart"),
            ("chart.win_probability", "22", "chart"),
            ("chart.latest_close", "720", "broker"),
        ]:
            self.assertFalse(check_citation(dict(field=field, value=value, source=source), context))
        self.assertTrue(check_citation(dict(field="chart.latest_close", value="720", source="chart"), context))


if __name__ == "__main__":
    unittest.main()

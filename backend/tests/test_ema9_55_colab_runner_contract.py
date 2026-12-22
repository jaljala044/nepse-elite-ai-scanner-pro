import ast
import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
NOTEBOOK_PATH = ROOT / "research" / "colab" / "ema_9_55_independent_qualification.ipynb"
MANIFEST_PATH = ROOT / "research" / "colab" / "run_manifest.template.json"
README_PATH = ROOT / "research" / "colab" / "README.md"
SOURCE_BRANCH = "chatgpt/phase8-ema9-55-research-rebased-20261221"
PINNED_COMMIT = "caeb9553938ebd617cff8246bcbc661928414810"


class EMA955ColabRunnerContractTests(unittest.TestCase):
    def test_notebook_is_pinned_to_clean_stack_pr789_implementation(self):
        notebook = json.loads(NOTEBOOK_PATH.read_text(encoding="utf-8"))
        self.assertEqual(notebook["nbformat"], 4)
        self.assertEqual(notebook["metadata"]["kernelspec"]["name"], "python3")
        source = "\n".join("".join(cell.get("source", [])) for cell in notebook["cells"])
        self.assertIn('SOURCE_BRANCH = "' + SOURCE_BRANCH + '"', source)
        self.assertIn('PINNED_COMMIT = "' + PINNED_COMMIT + '"', source)
        self.assertIn('"source_pr": 789', source)
        self.assertIn("test_ema9_55_research.py", source)
        self.assertIn("test_scanner_backtest_comparison.py", source)
        self.assertIn("NOT_EXECUTED_IN_COLAB", source)
        self.assertNotIn("from research.ema_9_55_reference", source)
        self.assertRegex(PINNED_COMMIT, r"^[0-9a-f]{40}$")

    def test_manifest_keeps_real_data_and_execution_gates_blocked(self):
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(manifest["source_branch"], SOURCE_BRANCH)
        self.assertEqual(manifest["source_commit"], PINNED_COMMIT)
        self.assertEqual(manifest["source_pr"], 789)
        self.assertEqual(manifest["colab_execution_status"], "NOT_EXECUTED")
        self.assertEqual(manifest["real_data_status"], "BLOCKED_REAL_DATA")
        self.assertEqual(manifest["real_data_reviewed_rows"], 0)
        self.assertEqual(manifest["real_data_admitted_symbols"], 0)
        self.assertEqual(manifest["exit_rules_status"], "CHAT_SPECIFICATION_RECONCILED_ORIGINAL_ARTIFACT_MISSING")
        self.assertEqual(manifest["original_prompt_artifact_status"], "MISSING")
        self.assertTrue(manifest["synthetic_fixtures_only"])
        self.assertFalse(manifest["historical_collection_performed"])
        self.assertFalse(manifest["production_signals_enabled"])
        self.assertFalse(manifest["performance_claims"])

    def test_runner_verifies_the_pinned_commit_and_source_branch(self):
        notebook = json.loads(NOTEBOOK_PATH.read_text(encoding="utf-8"))
        source = "\n".join("".join(cell.get("source", [])) for cell in notebook["cells"])
        self.assertIn('git("rev-parse", f"{PINNED_COMMIT}^{{commit}}")', source)
        self.assertIn('"--is-ancestor"', source)
        self.assertIn('git("rev-parse", "HEAD")', source)
        self.assertIn("source_commit_verified", source)
        self.assertIn("EXECUTION_ENVIRONMENT", source)
        self.assertIn("NON_COLAB_LOCAL_NOT_ACCEPTED", source)

    def test_emitted_manifest_matches_template_rule_provenance(self):
        notebook = json.loads(NOTEBOOK_PATH.read_text(encoding="utf-8"))
        template = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        statements = [
            stmt for cell in notebook["cells"] if cell["cell_type"] == "code"
            for stmt in ast.parse("".join(cell["source"])).body
        ]
        assignment = next(
            stmt for stmt in statements if isinstance(stmt, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "run_manifest"
                    for target in stmt.targets)
        )
        values = {ast.literal_eval(key): value
                  for key, value in zip(assignment.value.keys, assignment.value.values)}
        for field in ("exit_rules_status", "original_prompt_artifact_status", "rule_source"):
            self.assertEqual(ast.literal_eval(values[field]), template[field], field)

    def test_runner_persists_manifest_report_logs_and_bundle(self):
        notebook = json.loads(NOTEBOOK_PATH.read_text(encoding="utf-8"))
        source = "\n".join("".join(cell.get("source", [])) for cell in notebook["cells"])
        for artifact in ("run_manifest.json", "run_report.md", "test-logs", "run_bundle.zip"):
            self.assertIn(artifact, source)
        self.assertIn("test_results", source)
        self.assertIn("run_finished_utc", source)
        self.assertIn("hashlib.sha256", source)
        self.assertIn('run_manifest["outputs"]', source)

    def test_runner_does_not_download_or_reimplement_market_data(self):
        notebook = json.loads(NOTEBOOK_PATH.read_text(encoding="utf-8"))
        source = "\n".join("".join(cell.get("source", [])) for cell in notebook["cells"])
        readme = README_PATH.read_text(encoding="utf-8")
        self.assertNotIn("requests.get(", source)
        self.assertNotIn("yfinance", source.lower())
        self.assertNotIn("wget ", source)
        self.assertIn("does not duplicate", readme.lower())
        self.assertIn("no market-data download", readme.lower())


if __name__ == "__main__":
    unittest.main()

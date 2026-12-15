import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import historical_certification
from app.main import app
from tools.export_historical_certification_snapshot import project

URL = "/v1/research/historical-certification"
SECRET = "test-proxy-secret-not-a-real-credential-0123456789"
HEADERS = {"x-nepse-proxy-secret": SECRET, "x-nepse-subject": "ci-reviewer"}


class HistoricalCertificationTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.snapshot = json.loads(historical_certification.REPORT_PATH.read_bytes())
        environment = patch.dict(os.environ, {
            "NEPSE_DEPLOYMENT_MODE": "private",
            "NEPSE_PROXY_SECRET": SECRET,
        })
        environment.start()
        self.addCleanup(environment.stop)

    def test_reports_snapshot_behind_existing_authentication_gate(self):
        self.assertEqual(self.client.get(URL).status_code, 401)
        response = self.client.get(URL, headers=HEADERS)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.json(), self.snapshot)
        self.assertEqual(response.json()["owner_dispositions"], {
            "input_sha256": "aff75654434bffb2bf4cde44b581d48f52d86a70665c056a274c171a64c5b821",
            "supplied_pending": 5,
            "repeat_holds": 2,
            "conflict_holds": 1,
            "no_trade_holds": 1,
        })
        self.assertIsNone(response.json()["owner_verified"])
        self.assertIsNone(response.json()["independent_provider_verified"])

    def test_reads_counts_from_the_snapshot(self):
        self.snapshot["turnover"]["conflicts"] += 1
        self.snapshot["turnover"]["unverified"] -= 1
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.json"
            path.write_text(json.dumps(self.snapshot))
            with patch.object(historical_certification, "REPORT_PATH", path):
                response = self.client.get(URL, headers=HEADERS)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["turnover"], self.snapshot["turnover"])

    def test_missing_invalid_and_release_mutating_snapshots_fail_closed(self):
        variants = [
            (("owner_policy_review", "review_records"), 4968),
            (("owner_policy_review", "restricted_turnover"), 591),
            (("owner_policy_review", "identity_holds"), 2),
            (("owner_policy_review", "specific_approvals"), 1045),
            (("owner_policy_review", "policy_ci"), "FAILED"),
            (("owner_policy_review", "approval_artifact_integrity"), "FAILED"),
            (("owner_policy_review", "later_closure_files_unavailable"), False),
            (("owner_policy_review", "independently_certified"), 1),
            (("owner_policy_review", "admitted"), 1),
            (("ledger_records",), 0),
            (("volume_unverified",), self.snapshot["ledger_records"] + 1),
            (("ca_unverified",), True),
            (("turnover", "conflicts"), -1),
            (("turnover", "conflicts"), self.snapshot["turnover"]["conflicts"] + 1),
            (("owner_dispositions", "no_trade_holds"), self.snapshot["ledger_records"]),
            (("owner_dispositions", "input_sha256"), "not-a-digest"),
            (("owner_verified",), 0),
            (("independent_provider_verified",), 0),
            (("admitted_records",), 1),
            (("production_eligible_records",), 1),
            (("production_buy",), "ENABLED"),
            (("source", "artifact_sha256"), "not-a-digest"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.json"
            with patch.object(historical_certification, "REPORT_PATH", path):
                self.assertEqual(self.client.get(URL, headers=HEADERS).status_code, 503)
                for keys, value in variants:
                    with self.subTest(keys=keys, value=value):
                        report = copy.deepcopy(self.snapshot)
                        target = report if len(keys) == 1 else report[keys[0]]
                        target[keys[-1]] = value
                        path.write_text(json.dumps(report))
                        response = self.client.get(URL, headers=HEADERS)
                        self.assertEqual(response.status_code, 503)
                        self.assertEqual(response.headers["cache-control"], "no-store")
                        self.assertEqual(response.json(), {
                            "detail": "Historical certification snapshot unavailable",
                        })

    def test_exporter_rejects_an_unqualified_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "unqualified.zip"
            path.write_bytes(b"not the qualified archive")
            with self.assertRaisesRegex(ValueError, "Archive SHA-256"):
                project(path)

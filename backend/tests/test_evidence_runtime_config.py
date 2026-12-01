import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import evidence_runtime_config as erc
from app.evidence_store import persist_evidence_batch
from app.main import app
from app.raw_capture import build_capture_manifest


def _clean_env(**overrides):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("NEPSE_SECURITY_MASTER")
           and not k.startswith("NEPSE_QUARANTINE")
           and not k.startswith("NEPSE_CORPORATE_ACTIONS")
           and not k.startswith("NEPSE_EVIDENCE_DATABASE")
           and not k.startswith("NEPSE_SMTP")
           and not k.startswith("NEPSE_SMS")
           and not k.startswith("NEPSE_PUSH")}
    env.update(overrides)
    return env


def _write_json(path: Path, payload) -> str:
    path.write_text(json.dumps(payload))
    return str(path)


def _quarantine_ledger(directory: Path, exceptions=None) -> tuple[str, str]:
    ledger = {
        "schema_version": "1.0",
        "exceptions": exceptions or [],
        "counts": {"total_exception_records": len(exceptions or [])},
        "source_audit": {
            "repositories": {
                "jaljala044/nepse-smc-data": {"commit_sha": "a" * 40},
                "jaljala044/nepse-history-starter": {"commit_sha": "b" * 40},
            },
            "source_audit_report_sha256": "c" * 64,
        },
    }
    path = directory / "quarantine.json"
    raw = json.dumps(ledger, sort_keys=True).encode()
    path.write_bytes(raw)
    return str(path), hashlib.sha256(raw).hexdigest()


def _security_master(directory: Path, symbols=("NABIL",)) -> str:
    records = [{
        "security_id": f"SEC-{s}", "symbol": s, "instrument_type": "equity",
        "status": "active", "valid_from": "2020-01-01", "valid_to": None,
        "evidence_id": "master-ev", "evidence_tier": "primary_nepse_notice",
        "stable_id_verified": True, "effective_date_verified": True,
    } for s in symbols]
    path = directory / "security_master.json"
    _write_json(path, records)
    _write_provenance_sidecar(directory, path)
    return str(path)


def _write_provenance_sidecar(directory: Path, master_path: Path) -> None:
    prov = {
        "schema_version": "artifact_provenance.v1",
        "producer": "test-fixture",
        "artifact": master_path.name,
        "artifact_sha256": hashlib.sha256(
            master_path.read_bytes()).hexdigest(),
        "admission_sha256": "a" * 64,
        "admission_configured": True,
    }
    raw = json.dumps(prov, sort_keys=True).encode()
    (directory / (master_path.name + ".provenance.json")).write_bytes(raw)


def _provenance_env(directory: Path) -> dict:
    prov_path = directory / "security_master.json.provenance.json"
    return {
        "NEPSE_SECURITY_MASTER_PROVENANCE_JSON": str(prov_path),
        "NEPSE_SECURITY_MASTER_PROVENANCE_SHA256": hashlib.sha256(
            prov_path.read_bytes()).hexdigest(),
    }


def _seed_evidence_db(path: Path) -> str:
    db = path / "evidence.duckdb"
    payload = b"symbol,session_date,close\nNABIL,2026-11-28,200\n"
    manifest = build_capture_manifest(
        payload, source_id="fixture-src",
        source_url="https://example.invalid/ohlcv.csv",
        request_method="GET", request_metadata={"fixture": True},
        requested_at="2026-11-28T09:00:00Z", received_at="2026-11-28T09:00:02Z",
        claimed_session_date="2026-11-28", fetch_id="fx-diag",
        parser_version="ohlcv-csv-v1", rights_status="approved")
    persist_evidence_batch(payload, manifest, [{
        "source_row_number": 2, "record_type": "ohlcv", "symbol": "NABIL",
        "session_date": "2026-11-28", "close": "200",
    }], storage_root=path / "raw", database_path=db)
    return str(db)


class EvidenceRuntimeConfigTests(unittest.TestCase):
    def test_evidence_coverage_reports_unavailable_types(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            db = _seed_evidence_db(tmp)
            result = erc.check_evidence_coverage(db)
            self.assertEqual(result["status"], "configured")
            # Seeded DB has only an ohlcv record — every optional type
            # reports zero rather than healthy.
            self.assertEqual(result["counts"]["sector_membership"], 0)
            self.assertEqual(result["counts"]["broker"], 0)
            self.assertIn("sector_membership", result["unavailable_types"])
            result = erc.check_evidence_coverage(str(tmp))
            self.assertEqual(result["status"], "error")

    def test_security_master_reports_admission_binding(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            master = _security_master(tmp)
            with patch.dict(os.environ, _clean_env(
                    NEPSE_SECURITY_MASTER_JSON=master,
                    **_provenance_env(tmp)), clear=True):
                result = erc.check_security_master()
                self.assertEqual(result["authorization"],
                                 "independently_authorized")
                self.assertEqual(result["admission_binding"], "bound")

    def test_unconfigured_dependencies_fail_closed(self):
        with patch.dict(os.environ, _clean_env(), clear=True):
            self.assertEqual(erc.check_quarantine_ledger()["status"], "unconfigured")
            self.assertEqual(erc.check_security_master()["status"], "unconfigured")
            self.assertEqual(erc.check_corporate_actions()["status"], "unconfigured")
            report = erc.diagnose(database_path=":memory:")
            self.assertFalse(report["valuation_ready"])
            self.assertEqual(report["policy"],
                             "fail_closed_no_verified_valuation_without_all_dependencies")

    def test_quarantine_requires_complete_sha256_pin(self):
        with tempfile.TemporaryDirectory() as td:
            qpath, qsha = _quarantine_ledger(Path(td))
            with patch.dict(os.environ, _clean_env(
                    NEPSE_QUARANTINE_LEDGER=qpath), clear=True):
                self.assertEqual(erc.check_quarantine_ledger()["status"], "invalid")
            with patch.dict(os.environ, _clean_env(
                    NEPSE_QUARANTINE_LEDGER=qpath,
                    NEPSE_QUARANTINE_LEDGER_SHA256="0" * 64), clear=True):
                self.assertEqual(erc.check_quarantine_ledger()["status"], "invalid")
            with patch.dict(os.environ, _clean_env(
                    NEPSE_QUARANTINE_LEDGER=qpath,
                    NEPSE_QUARANTINE_LEDGER_SHA256=qsha), clear=True):
                result = erc.check_quarantine_ledger()
                self.assertEqual(result["status"], "configured")
                self.assertIn("0 pinned exception keys", result["detail"])

    def test_security_master_validation(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            master = _security_master(tmp, ("NABIL", "HAL"))
            with patch.dict(os.environ, _clean_env(
                    NEPSE_SECURITY_MASTER_JSON=master,
                    **_provenance_env(tmp)), clear=True):
                result = erc.check_security_master()
                self.assertEqual(result["status"], "configured")
                self.assertIn("2 effective-dated identities", result["detail"])
            bad = tmp / "bad.json"
            bad.write_text("{not json")
            with patch.dict(os.environ, _clean_env(
                    NEPSE_SECURITY_MASTER_JSON=str(bad)), clear=True):
                self.assertEqual(erc.check_security_master()["status"], "invalid")
            empty = _write_json(tmp / "empty.json", [])
            with patch.dict(os.environ, _clean_env(
                    NEPSE_SECURITY_MASTER_JSON=empty), clear=True):
                self.assertEqual(erc.check_security_master()["status"], "invalid")
            missing_field = _write_json(tmp / "missing.json", [{"symbol": "X"}])
            with patch.dict(os.environ, _clean_env(
                    NEPSE_SECURITY_MASTER_JSON=missing_field), clear=True):
                self.assertEqual(erc.check_security_master()["status"], "invalid")
            # PA-03 loader hardening: overlapping lifecycle intervals across
            # distinct security IDs must fail closed, not resolve.
            overlap = _write_json(tmp / "overlap.json", [
                {"security_id": "1", "symbol": "DUP", "instrument_type": "equity",
                 "status": "active", "valid_from": "2020-01-01", "valid_to": None,
                 "evidence_id": "ev1", "evidence_tier": "primary_nepse_notice",
                 "stable_id_verified": True, "effective_date_verified": True},
                {"security_id": "2", "symbol": "DUP", "instrument_type": "equity",
                 "status": "active", "valid_from": "2021-01-01", "valid_to": None,
                 "evidence_id": "ev2", "evidence_tier": "primary_nepse_notice",
                 "stable_id_verified": True, "effective_date_verified": True},
            ])
            with patch.dict(os.environ, _clean_env(
                    NEPSE_SECURITY_MASTER_JSON=overlap), clear=True):
                self.assertEqual(erc.check_security_master()["status"], "invalid")

    def test_corporate_actions_optional_but_validated(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            actions = _write_json(tmp / "ca.json", [{
                "action_id": "ca-1", "security_id": "SEC-NABIL",
                "action_type": "bonus", "ex_date": "2026-06-01",
                "announced_at": "2026-05-20T00:00:00+00:00",
                "available_at": "2026-05-21T00:00:00+00:00",
                "factor": 0.5, "evidence_id": "ca-ev",
                "evidence_tier": "primary_nepse_notice",
                "verification_status": "verified_primary",
                "adjustment_factor_verified": True}])
            with patch.dict(os.environ, _clean_env(
                    NEPSE_CORPORATE_ACTIONS_JSON=actions), clear=True):
                result = erc.check_corporate_actions()
                self.assertEqual(result["status"], "configured")
                self.assertIn("1 action records", result["detail"])
            bad = tmp / "ca-bad.json"
            bad.write_text("[]")
            with patch.dict(os.environ, _clean_env(
                    NEPSE_CORPORATE_ACTIONS_JSON=str(bad)), clear=True):
                # empty list is valid JSON but zero records -> still configured
                self.assertEqual(erc.check_corporate_actions()["status"], "configured")

    def test_evidence_database_probe(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            db = _seed_evidence_db(tmp)
            result = erc.check_evidence_database(db)
            self.assertEqual(result["status"], "configured")
            # A directory path cannot host a DuckDB file -> probe error.
            result = erc.check_evidence_database(str(tmp))
            self.assertEqual(result["status"], "error")

    def test_notification_transports_never_expose_secrets(self):
        with patch.dict(os.environ, _clean_env(
                NEPSE_SMTP_CONFIG=json.dumps({
                    "transport": "smtp", "host": "smtp.example.invalid",
                    "port": 587, "from_address": "alerts@example.invalid",
                    "username": "user",
                    "password": "super-secret-value"})), clear=True):
            transports = erc.check_notification_transports()
            self.assertIn("email", transports)
            self.assertTrue(transports["email"]["configured"])
            self.assertEqual(transports["email"]["transport"], "smtp")
            self.assertNotIn("super-secret-value", json.dumps(transports))
            self.assertFalse(transports["sms"]["configured"])

    def test_valuation_ready_requires_all_core_dependencies(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            db = _seed_evidence_db(tmp)
            qpath, qsha = _quarantine_ledger(tmp)
            master = _security_master(tmp)
            with patch.dict(os.environ, _clean_env(
                    NEPSE_EVIDENCE_DATABASE=db,
                    NEPSE_QUARANTINE_LEDGER=qpath,
                    NEPSE_QUARANTINE_LEDGER_SHA256=qsha,
                    NEPSE_SECURITY_MASTER_JSON=master,
                    **_provenance_env(tmp)), clear=True):
                report = erc.diagnose(database_path=db)
                self.assertTrue(report["valuation_ready"])
                self.assertEqual(report["evidence_database"]["status"], "configured")
                self.assertEqual(report["quarantine_ledger"]["status"], "configured")
                self.assertEqual(report["security_master"]["status"], "configured")


class EvidenceRuntimeRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp = Path(self.tmp.name)
        qpath, qsha = _quarantine_ledger(tmp)
        db = _seed_evidence_db(tmp)
        self.env = patch.dict(os.environ, _clean_env(
            NEPSE_PRIVATE_DB=str(tmp / "accounts.sqlite3"),
            NEPSE_PORTFOLIO_DB=str(tmp / "portfolio.sqlite3"),
            NEPSE_PROXY_SECRET="x" * 40,
            NEPSE_EVIDENCE_DATABASE=db,
            NEPSE_QUARANTINE_LEDGER=qpath,
            NEPSE_QUARANTINE_LEDGER_SHA256=qsha,
            NEPSE_SECURITY_MASTER_JSON=_security_master(tmp),
            **_provenance_env(tmp)), clear=True)
        self.env.start()
        self.client = TestClient(app)
        self.headers = {"x-nepse-proxy-secret": "x" * 40,
                        "x-nepse-subject": "investor-1"}

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_evidence_runtime_requires_authentication(self):
        self.assertEqual(self.client.get("/v1/portfolios/evidence-runtime").status_code, 401)

    def test_evidence_runtime_route_not_captured_by_portfolio_id(self):
        response = self.client.get("/v1/portfolios/evidence-runtime",
                                   headers=self.headers)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        for key in ("evidence_database", "quarantine_ledger", "security_master",
                    "corporate_actions", "notification_transports",
                    "valuation_ready", "policy"):
            self.assertIn(key, body)
        self.assertTrue(body["valuation_ready"])
        self.assertEqual(body["quarantine_ledger"]["status"], "configured")
        self.assertEqual(body["security_master"]["status"], "configured")
        # Diagnostics must not leak record payloads or secrets.
        self.assertNotIn("records", json.dumps(body))


if __name__ == "__main__":
    unittest.main()

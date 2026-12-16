"""Integrated staging acceptance for the portfolio evidence boundary.

Exercises the full fail-closed pipeline end-to-end with explicitly
synthetic fixtures: seeded evidence store (OHLCV marks + effective-dated
sector membership), pinned quarantine ledger, security master, corporate
actions and a simulated SMS transport. No production evidence is used or
promoted; every artifact is generated inside a TemporaryDirectory.
"""
import hashlib
import json
import os
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from tests.private_store_fixtures import private_temp_directory
from fastapi.testclient import TestClient

from app.evidence_store import load_evidence_records, persist_evidence_batch
from app.main import app
from app.raw_capture import build_capture_manifest


def _quarantine_ledger(directory: Path) -> tuple[str, str]:
    ledger = {
        "schema_version": "1.0",
        "exceptions": [],
        "counts": {"total_exception_records": 0},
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


def _security_master(directory: Path, symbols=("NABIL", "HAL")) -> str:
    records = [{
        "security_id": f"SEC-{s}", "symbol": s, "instrument_type": "equity",
        "status": "active", "valid_from": "2020-01-01", "valid_to": None,
        "evidence_id": "master-ev", "evidence_tier": "primary_nepse_notice",
        "stable_id_verified": True, "effective_date_verified": True,
    } for s in symbols]
    path = directory / "security_master.json"
    path.write_text(json.dumps(records))
    prov = {
        "schema_version": "artifact_provenance.v1",
        "producer": "test-fixture",
        "artifact": path.name,
        "artifact_sha256": hashlib.sha256(
            path.read_bytes()).hexdigest(),
        "admission_sha256": "a" * 64,
        "admission_configured": True,
    }
    prov_path = directory / "security_master.json.provenance.json"
    raw = json.dumps(prov, sort_keys=True).encode()
    prov_path.write_bytes(raw)
    return str(path)


def _corporate_actions(directory: Path) -> str:
    path = directory / "corporate_actions.json"
    path.write_text(json.dumps([{
        "action_id": "ca-staging-1", "security_id": "SEC-NABIL",
        "action_type": "bonus", "ex_date": "2026-06-01",
        "announced_at": "2026-05-20T00:00:00+00:00",
        "available_at": "2026-05-21T00:00:00+00:00",
        "factor": 0.5, "evidence_id": "ca-ev",
        "evidence_tier": "primary_nepse_notice",
        "verification_status": "verified_primary",
        "adjustment_factor_verified": True}]))
    return str(path)


class PortfolioStagingAcceptanceTests(unittest.TestCase):
    """One synthetic staging environment exercising every integration seam."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = private_temp_directory()
        tmp = Path(cls.tmp.name)
        cls.session = (date.today() - timedelta(days=1)).isoformat()
        cls.received = f"{cls.session}T09:00:02+00:00"

        cls.db = tmp / "evidence.duckdb"
        os.environ["NEPSE_EVIDENCE_DATABASE"] = str(cls.db)

        # OHLCV marks for two positions.
        for symbol, close in (("NABIL", "200"), ("HAL", "60")):
            payload = (f"symbol,session_date,close\n{symbol},{cls.session},{close}\n"
                       ).encode()
            manifest = build_capture_manifest(
                payload, source_id="staging-src",
                source_url="https://example.invalid/ohlcv.csv",
                request_method="GET", request_metadata={"staging": True},
                requested_at=f"{cls.session}T09:00:00Z",
                received_at=f"{cls.session}T09:00:02Z",
                claimed_session_date=cls.session,
                fetch_id=f"stg-{symbol}", parser_version="ohlcv-csv-v1",
                rights_status="approved")
            persist_evidence_batch(payload, manifest, [{
                "source_row_number": 2, "record_type": "ohlcv",
                "symbol": symbol, "session_date": cls.session,
                "close": close}],
                storage_root=tmp / "raw", database_path=cls.db)

        # Effective-dated sector membership records in the same store.
        for symbol, sector in (("NABIL", "Banking"), ("HAL", "Hydro")):
            payload = b"membership\n"
            manifest = build_capture_manifest(
                payload, source_id="staging-src",
                source_url="https://example.invalid/membership.csv",
                request_method="GET", request_metadata={"staging": True},
                requested_at=f"{cls.session}T09:00:00Z",
                received_at=f"{cls.session}T09:00:02Z",
                claimed_session_date=cls.session,
                fetch_id=f"stg-mem-{symbol}", parser_version="membership-v1",
                rights_status="approved")
            persist_evidence_batch(payload, manifest, [{
                "source_row_number": 2, "record_type": "sector_membership",
                "symbol": symbol, "sector": sector,
                "security_id": f"SEC-{symbol}",
                "effective_from": "2020-01-01", "effective_to": None,
                "session_date": cls.session}],
                storage_root=tmp / "raw", database_path=cls.db)

        # Post-admission verified/final promotion of the seeded records.
        import duckdb
        con = duckdb.connect(str(cls.db))
        con.execute("UPDATE normalized_evidence_records SET "
                    "source_validation_status='verified', finality_status='final'")
        con.close()

        qpath, qsha = _quarantine_ledger(tmp)
        cls.env = patch.dict(os.environ, {
            "NEPSE_PRIVATE_DB": str(tmp / "accounts.sqlite3"),
            "NEPSE_PORTFOLIO_DB": str(tmp / "portfolio.sqlite3"),
            "NEPSE_PROXY_SECRET": "x" * 40,
            "NEPSE_QUARANTINE_LEDGER": qpath,
            "NEPSE_QUARANTINE_LEDGER_SHA256": qsha,
            "NEPSE_SECURITY_MASTER_JSON": _security_master(tmp),
            "NEPSE_SECURITY_MASTER_PROVENANCE_JSON": str(
                tmp / "security_master.json.provenance.json"),
            "NEPSE_SECURITY_MASTER_PROVENANCE_SHA256": hashlib.sha256(
                (tmp / "security_master.json.provenance.json")
                .read_bytes()).hexdigest(),
            "NEPSE_CORPORATE_ACTIONS_JSON": _corporate_actions(tmp),
            "NEPSE_SMS_CONFIG": json.dumps({
                "transport": "log", "provider": "staging",
                "api_base": "https://example.invalid/sms"}),
        })
        cls.env.start()
        cls.client = TestClient(app)
        cls.headers = {"x-nepse-proxy-secret": "x" * 40,
                       "x-nepse-subject": "staging-investor"}

        created = cls.client.post("/v1/portfolios", headers=cls.headers,
                                  json={"name": "Staging"})
        cls.pid = created.json()["id"]
        for symbol, qty, price in (("NABIL", "10", "100"), ("HAL", "10", "50")):
            cls.client.post(f"/v1/portfolios/{cls.pid}/transactions",
                            headers=cls.headers,
                            json={"symbol": symbol, "side": "BUY",
                                  "quantity": qty, "price": price,
                                  "fees": "0", "trade_date": cls.session})

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.tmp.cleanup()

    def _record_id(self, symbol, close):
        for row in load_evidence_records(database_path=self.db):
            if row.get("symbol") == symbol and row.get("close") == close:
                return row["record_id"]
        self.fail(f"seeded mark for {symbol} not found")

    def test_runtime_diagnostics_report_all_dependencies_configured(self):
        response = self.client.get("/v1/portfolios/evidence-runtime",
                                   headers=self.headers)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["valuation_ready"])
        self.assertEqual(body["security_master"]["status"], "configured")
        self.assertEqual(body["quarantine_ledger"]["status"], "configured")
        self.assertEqual(body["corporate_actions"]["status"], "configured")
        self.assertTrue(body["notification_transports"]["sms"]["configured"])

    def test_complete_verified_valuation_with_sector_exposure(self):
        marks = {"NABIL": self._record_id("NABIL", "200"),
                 "HAL": self._record_id("HAL", "60")}
        response = self.client.post(f"/v1/portfolios/{self.pid}/dashboard",
                                    headers=self.headers, json={"marks": marks})
        self.assertEqual(response.status_code, 200)
        totals = response.json()["totals"]
        self.assertEqual(totals["valuation_status"],
                         "complete_verified_valuation")
        # NABIL 10x200 + HAL 10x60 = 2600
        self.assertEqual(totals["market_value"], "2600")
        # NABIL 10x(200-100) + HAL 10x(60-50) = 1100
        self.assertEqual(totals["unrealized_pnl"], "1100")
        self.assertEqual(totals["valuation_coverage"], "2/2")
        self.assertEqual(totals["missing_price_count"], 0)
        exposure = response.json()["sector_exposure"]
        self.assertEqual(exposure["status"], "available")
        self.assertEqual(exposure["weights"].get("Banking"), "0.6666666666666666666666666667")
        self.assertEqual(exposure["weights"].get("Hydro"), "0.3333333333333333333333333333")
        # Corporate-action status is review-only, never auto-applied.
        nabil = next(p for p in response.json()["positions"]
                     if p["symbol"] == "NABIL")
        self.assertEqual(nabil["corporate_action_status"],
                         "verified_adjustments_available_review_only")
        self.assertEqual(nabil["quantity"], "10")

    def test_unmarked_dashboard_is_cost_basis_only(self):
        response = self.client.get(f"/v1/portfolios/{self.pid}/dashboard",
                                   headers=self.headers)
        totals = response.json()["totals"]
        self.assertEqual(totals["valuation_status"],
                         "cost_basis_only_valuation_unavailable")
        self.assertIsNone(totals["market_value"])
        self.assertIsNone(totals["partial_market_value"])

    def test_alert_notification_dispatch_simulated_end_to_end(self):
        marks = {"NABIL": self._record_id("NABIL", "200")}
        self.client.post(f"/v1/portfolios/{self.pid}/alerts",
                         headers=self.headers,
                         json={"alert_type": "target", "symbol": "NABIL",
                               "params": {"level": "150"}})
        # SMS destination with simulated (log) transport.
        pref = self.client.put(
            f"/v1/portfolios/{self.pid}/notification-preferences",
            headers=self.headers,
            json={"channel": "sms", "destination": "+9779812345678",
                  "enabled": True})
        self.assertEqual(pref.status_code, 200)
        evaluated = self.client.post(f"/v1/portfolios/{self.pid}/alerts/evaluate",
                                     headers=self.headers,
                                     json={"marks": marks})
        self.assertEqual(evaluated.json()["results"][0]["status"], "triggered")
        outbox = self.client.get(f"/v1/portfolios/{self.pid}/notifications/outbox",
                                 headers=self.headers).json()
        self.assertGreaterEqual(outbox.get("pending", 0), 1)
        dispatched = self.client.post(
            f"/v1/portfolios/{self.pid}/notifications/dispatch",
            headers=self.headers)
        self.assertEqual(dispatched.status_code, 200)
        self.assertGreaterEqual(dispatched.json().get("processed", 0), 1)
        outbox = self.client.get(f"/v1/portfolios/{self.pid}/notifications/outbox",
                                 headers=self.headers).json()
        by_status = outbox.get("by_status", {})
        # Log transport can only ever report simulated, never sent/delivered.
        self.assertGreaterEqual(by_status.get("simulated", 0), 1)
        self.assertEqual(by_status.get("sent", 0), 0)

    def test_csv_export_and_report_with_marks(self):
        marks = {"NABIL": self._record_id("NABIL", "200"),
                 "HAL": self._record_id("HAL", "60")}
        exported = self.client.post(
            f"/v1/portfolios/{self.pid}/export/positions",
            headers=self.headers, json={"marks": marks})
        self.assertEqual(exported.status_code, 200)
        self.assertIn("NABIL", exported.text)
        report = self.client.post(f"/v1/portfolios/{self.pid}/report",
                                  headers=self.headers, json={"marks": marks})
        self.assertEqual(report.status_code, 200)
        self.assertFalse(report.json()["production_eligible"])


if __name__ == "__main__":
    unittest.main()

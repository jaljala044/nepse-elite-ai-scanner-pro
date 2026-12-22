import os
import unittest
from pathlib import Path
from unittest.mock import patch
from datetime import datetime, timezone

import hashlib
import json

from tests.private_store_fixtures import private_temp_directory
from fastapi.testclient import TestClient
from app.main import app
from app.evidence_store import persist_evidence_batch
from app.raw_capture import build_capture_manifest
import duckdb


def _write_quarantine_ledger(directory: Path) -> tuple[str, str]:
    """Minimal valid pinned quarantine ledger with zero exceptions."""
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


def _write_security_master(directory: Path, symbols=("NABIL",)) -> str:
    records = [{
        "security_id": f"SEC-{s}", "symbol": s, "instrument_type": "equity",
        "status": "active", "valid_from": "2020-01-01", "valid_to": None,
        "evidence_id": "master-ev", "evidence_tier": "primary_nepse_notice",
        "stable_id_verified": True, "effective_date_verified": True,
    } for s in symbols]
    path = directory / "security_master.json"
    path.write_text(json.dumps(records))
    _write_provenance(directory, path)
    return str(path)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_provenance(directory: Path, master_path: Path) -> tuple[str, str]:
    """Synthetic provenance sidecar for flagged test fixtures (AC-01)."""
    prov = {
        "schema_version": "artifact_provenance.v1",
        "producer": "test-fixture",
        "artifact": master_path.name,
        "artifact_sha256": hashlib.sha256(
            master_path.read_bytes()).hexdigest(),
        "admission_sha256": "a" * 64,
        "admission_configured": True,
    }
    path = directory / (master_path.name + ".provenance.json")
    raw = json.dumps(prov, sort_keys=True).encode()
    path.write_bytes(raw)
    return str(path), hashlib.sha256(raw).hexdigest()


class PortfolioAnalyticsRouteTests(unittest.TestCase):
    def setUp(self):
        # Freeze only the evidence clock for the dated synthetic marks.
        frozen_now = datetime.now(timezone.utc)
        clock = patch("app.portfolio_evidence._now",
                      return_value=frozen_now)
        clock.start()
        self.addCleanup(clock.stop)
        self.tmp = private_temp_directory()
        tmp = Path(self.tmp.name)
        qpath, qsha = _write_quarantine_ledger(tmp)
        self.env = patch.dict(os.environ, {
            "NEPSE_PRIVATE_DB": str(tmp / "accounts.sqlite3"),
            "NEPSE_PORTFOLIO_DB": str(tmp / "portfolio.sqlite3"),
            "NEPSE_PROXY_SECRET": "x" * 40,
            "NEPSE_QUARANTINE_LEDGER": qpath,
            "NEPSE_QUARANTINE_LEDGER_SHA256": qsha,
            "NEPSE_SECURITY_MASTER_JSON": _write_security_master(tmp, ("NABIL", "HAL")),
            "NEPSE_SECURITY_MASTER_PROVENANCE_JSON": str(
                tmp / "security_master.json.provenance.json"),
            "NEPSE_SECURITY_MASTER_PROVENANCE_SHA256": _sha256_file(
                tmp / "security_master.json.provenance.json"),
        })
        self.env.start()
        self.client = TestClient(app)
        self.headers = {"x-nepse-proxy-secret": "x" * 40, "x-nepse-subject": "investor-1"}
        self.other = {"x-nepse-proxy-secret": "x" * 40, "x-nepse-subject": "investor-2"}
        created = self.client.post("/v1/portfolios", headers=self.headers,
                                   json={"name": "Core"})
        self.pid = created.json()["id"]
        self.client.post(f"/v1/portfolios/{self.pid}/transactions", headers=self.headers,
                         json={"symbol": "NABIL", "side": "BUY", "quantity": "10",
                               "price": "100", "fees": "0", "trade_date": "2026-01-10"})

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_analytics_endpoints_require_authentication(self):
        for path in (f"/v1/portfolios/{self.pid}/dashboard",
                     f"/v1/portfolios/{self.pid}/report",
                     f"/v1/portfolios/{self.pid}/alerts",
                     f"/v1/portfolios/{self.pid}/export/transactions"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 401)

    def test_dashboard_report_and_holding_endpoints(self):
        dash = self.client.get(f"/v1/portfolios/{self.pid}/dashboard", headers=self.headers)
        self.assertEqual(dash.status_code, 200)
        body = dash.json()
        self.assertEqual(body["totals"]["position_count"], 1)
        self.assertIsNone(body["recommendation"])
        holding = self.client.get(f"/v1/portfolios/{self.pid}/holdings/NABIL",
                                  headers=self.headers)
        self.assertEqual(holding.status_code, 200)
        self.assertEqual(holding.json()["status"], "recorded_position")
        report = self.client.get(f"/v1/portfolios/{self.pid}/report", headers=self.headers)
        self.assertEqual(report.status_code, 200)
        self.assertFalse(report.json()["production_eligible"])

    def test_owner_isolation_on_analytics(self):
        self.assertEqual(
            self.client.get(f"/v1/portfolios/{self.pid}/dashboard",
                            headers=self.other).status_code, 404)
        self.assertEqual(
            self.client.get(f"/v1/portfolios/{self.pid}/report",
                            headers=self.other).status_code, 404)
        self.assertEqual(
            self.client.get(f"/v1/portfolios/{self.pid}/alerts",
                            headers=self.other).status_code, 404)

    def test_alert_crud_evaluate_and_acknowledge(self):
        created = self.client.post(f"/v1/portfolios/{self.pid}/alerts",
                                   headers=self.headers,
                                   json={"alert_type": "concentration", "symbol": "NABIL",
                                         "params": {"threshold": "0.5"}})
        self.assertEqual(created.status_code, 201)
        alert = created.json()
        listed = self.client.get(f"/v1/portfolios/{self.pid}/alerts",
                                 headers=self.headers).json()["alerts"]
        self.assertEqual(len(listed), 1)
        evaluated = self.client.post(f"/v1/portfolios/{self.pid}/alerts/evaluate?as_of=2026-11-30",
                                     headers=self.headers, json={})
        self.assertEqual(evaluated.status_code, 200)
        result = evaluated.json()["results"][0]
        self.assertEqual(result["status"], "triggered")
        self.assertIsNotNone(result["event_id"])
        history = self.client.get(f"/v1/portfolios/{self.pid}/alerts/history",
                                  headers=self.headers).json()["events"]
        self.assertTrue(any(e["evaluation"] == "triggered" for e in history))
        ack = self.client.post(f"/v1/portfolios/alerts/events/{result['event_id']}/acknowledge",
                               headers=self.headers)
        self.assertEqual(ack.status_code, 200)
        self.assertIsNotNone(ack.json()["acknowledged_at"])
        paused = self.client.patch(f"/v1/portfolios/alerts/{alert['id']}",
                                   headers=self.headers, json={"state": "paused"})
        self.assertEqual(paused.status_code, 200)
        self.assertEqual(paused.json()["state"], "paused")
        # other owner cannot touch the alert
        self.assertEqual(
            self.client.patch(f"/v1/portfolios/alerts/{alert['id']}",
                              headers=self.other, json={"state": "active"}).status_code, 404)

    def _seed_admitted_mark(self, symbol, close, session=None):
        """Persist a fresh, date-consistent capture then simulate admission."""
        from app import portfolio_evidence
        mark_time = portfolio_evidence._now()
        session = session or mark_time.date().isoformat()
        captured_at = mark_time.isoformat()
        db = Path(self.tmp.name) / "evidence.duckdb"
        os.environ["NEPSE_EVIDENCE_DATABASE"] = str(db)
        payload = f"symbol,session_date,close\n{symbol},{session},{close}\n".encode()
        manifest = build_capture_manifest(
            payload, source_id="fixture-src",
            source_url="https://example.invalid/ohlcv.csv",
            request_method="GET", request_metadata={"fixture": True},
            requested_at=captured_at, received_at=captured_at,
            claimed_session_date=session, fetch_id=f"fx-{symbol}-{close}",
            parser_version="ohlcv-csv-v1", rights_status="approved")
        persist_evidence_batch(payload, manifest, [{
            "source_row_number": 2, "record_type": "ohlcv", "symbol": symbol,
            "session_date": session, "close": close,
        }], storage_root=Path(self.tmp.name) / "raw", database_path=db)
        con = duckdb.connect(str(db))
        con.execute("UPDATE normalized_evidence_records SET "
                    "source_validation_status='verified', finality_status='final'")
        con.close()
        rows = __import__("app.evidence_store", fromlist=["load_evidence_records"]) \
            .load_evidence_records(database_path=db)
        for row in rows:
            if row.get("symbol") == symbol and row.get("close") == close:
                return row["record_id"]
        raise AssertionError("seeded record not found")

    def test_price_alert_unavailable_without_marks(self):
        self.client.post(f"/v1/portfolios/{self.pid}/alerts", headers=self.headers,
                         json={"alert_type": "target", "symbol": "NABIL",
                               "params": {"level": "150"}})
        evaluated = self.client.post(f"/v1/portfolios/{self.pid}/alerts/evaluate",
                                     headers=self.headers, json={})
        self.assertEqual(evaluated.json()["results"][0]["status"], "unavailable")
        # forged verified flag + invented evidence id -> still unavailable
        evaluated = self.client.post(f"/v1/portfolios/{self.pid}/alerts/evaluate",
                                     headers=self.headers,
                                     json={"marks": {"NABIL": {"price": "200",
                                                              "as_of": "2026-11-30",
                                                              "evidence_id": "ev-1",
                                                              "verified": True}}})
        self.assertEqual(evaluated.json()["results"][0]["status"], "unavailable")
        # admitted server-side evidence resolves and can trigger
        analysis_date = datetime.now(timezone.utc).date().isoformat()
        rid = self._seed_admitted_mark("NABIL", "200", session=analysis_date)
        evaluated = self.client.post(
            f"/v1/portfolios/{self.pid}/alerts/evaluate?as_of={analysis_date}",
            headers=self.headers, json={"marks": {"NABIL": rid}})
        self.assertEqual(evaluated.json()["results"][0]["status"], "triggered")

    def test_holding_plan_and_sizing_routes(self):
        plan = {"horizon": "long_term", "risk_preference": "balanced",
                "scenarios": [{"action": "hold", "condition": "x"}]}
        put = self.client.put(f"/v1/portfolios/{self.pid}/holdings/NABIL/plan",
                              headers=self.headers, json={"plan": plan})
        self.assertEqual(put.status_code, 200)
        get = self.client.get(f"/v1/portfolios/{self.pid}/holdings/NABIL/plan",
                              headers=self.headers)
        self.assertEqual(get.status_code, 200)
        sizing = self.client.post(f"/v1/portfolios/{self.pid}/positions/NABIL/sizing",
                                  headers=self.headers,
                                  json={"target_weight": "0.5"})
        self.assertEqual(sizing.status_code, 200)
        self.assertEqual(sizing.json()["status"], "unavailable_no_verified_price")
        bad = self.client.post(f"/v1/portfolios/{self.pid}/positions/NABIL/sizing",
                               headers=self.headers,
                               json={"target_weight": "2"})
        self.assertEqual(bad.status_code, 422)

    def test_export_endpoints(self):
        tx = self.client.get(f"/v1/portfolios/{self.pid}/export/transactions",
                             headers=self.headers)
        self.assertEqual(tx.status_code, 200)
        self.assertIn("NABIL", tx.text)
        pos = self.client.get(f"/v1/portfolios/{self.pid}/export/positions",
                              headers=self.headers)
        self.assertEqual(pos.status_code, 200)
        self.assertIn("valuation_status", pos.text)

    def test_partial_vs_complete_valuation_via_post_dashboard(self):
        self.client.post(f"/v1/portfolios/{self.pid}/transactions", headers=self.headers,
                         json={"symbol": "HAL", "side": "BUY", "quantity": "5",
                               "price": "50", "fees": "0", "trade_date": "2026-06-01"})
        analysis_date = datetime.now(timezone.utc).date().isoformat()
        rid_n = self._seed_admitted_mark("NABIL", "200", session=analysis_date)
        rid_h = self._seed_admitted_mark("HAL", "60", session=analysis_date)
        # partial coverage: only NABIL resolves
        dash = self.client.post(
            f"/v1/portfolios/{self.pid}/dashboard?as_of={analysis_date}",
            headers=self.headers, json={"marks": {"NABIL": rid_n}})
        self.assertEqual(dash.status_code, 200)
        totals = dash.json()["totals"]
        self.assertEqual(totals["valuation_status"], "partial_verified_valuation")
        self.assertIsNone(totals["market_value"])
        self.assertIsNotNone(totals["partial_market_value"])
        self.assertEqual(totals["valuation_coverage"], "1/2")
        self.assertEqual(totals["missing_price_count"], 1)
        # complete coverage: both resolve
        dash = self.client.post(
            f"/v1/portfolios/{self.pid}/dashboard?as_of={analysis_date}",
            headers=self.headers,
            json={"marks": {"NABIL": rid_n, "HAL": rid_h}})
        totals = dash.json()["totals"]
        self.assertEqual(totals["valuation_status"], "complete_verified_valuation")
        self.assertIsNotNone(totals["market_value"])
        self.assertIsNotNone(totals["unrealized_pnl"])

    def test_evidence_runtime_diagnostics_endpoint(self):
        self.assertEqual(self.client.get("/v1/portfolios/evidence-runtime").status_code, 401)
        res = self.client.get("/v1/portfolios/evidence-runtime", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["valuation_ready"])
        self.assertEqual(body["quarantine_ledger"]["status"], "configured")
        self.assertEqual(body["security_master"]["status"], "configured")
        # another owner sees the same non-secret diagnostics
        res2 = self.client.get("/v1/portfolios/evidence-runtime", headers=self.other)
        self.assertEqual(res2.status_code, 200)

    def test_alert_trigger_generates_notification_event(self):
        self.client.put(f"/v1/portfolios/{self.pid}/notification-preferences",
                        headers=self.headers,
                        json={"channel": "email", "destination": "a@example.com"})
        self.client.post(f"/v1/portfolios/{self.pid}/alerts", headers=self.headers,
                         json={"alert_type": "concentration", "symbol": "NABIL",
                               "params": {"threshold": "0.5"}})
        evaluated = self.client.post(f"/v1/portfolios/{self.pid}/alerts/evaluate",
                                     headers=self.headers, json={})
        self.assertEqual(evaluated.json()["results"][0]["status"], "triggered")
        outbox = self.client.get(f"/v1/portfolios/{self.pid}/notifications/outbox",
                                 headers=self.headers).json()
        self.assertEqual(outbox["pending"], 1)


if __name__ == "__main__":
    unittest.main()

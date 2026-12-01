"""V3.1 research endpoint registration and smoke tests (synthetic evidence)."""
import unittest

from fastapi.testclient import TestClient

from app.main import app
from test_market_health_pipeline import (
    DECISION_TIME, calendar_evidence, calendar_manifest, equity_rows,
    index_rows, manifest, sector_features, sessions, turnover_rows,
)


class V31ResearchEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_routes_registered(self):
        paths = {route.path for route in app.routes}
        for path in ("/v1/research/trade-plan", "/v1/research/risk-gates",
                     "/v1/research/investment-review",
                     "/v1/research/market-health",
                     "/v1/research/horizon-screen"):
            self.assertIn(path, paths)

    def _market_health_payload(self, full=True):
        calendar = sessions(271)
        symbols = ["AAA", "BBB", "CCC", "DDD", "EEE"]
        as_of = calendar[-1]
        return {
            "index_rows": index_rows(calendar) if full else [],
            "equity_ohlcv_rows": equity_rows(symbols, calendar) if full else [],
            "market_summary_rows": turnover_rows(calendar) if full else [],
            "session_dates": calendar,
            "session_calendar_evidence": calendar_evidence(calendar),
            "session_calendar_manifest": calendar_manifest(calendar),
            "expected_symbols": symbols,
            "equity_universe_provenance": manifest(
                "verified-mature-equity-universe-v1", as_of),
            "sector_features": (sector_features(as_of) if full else
                                {"status": "insufficient_evidence",
                                 "as_of_session": as_of, "sectors": {}}),
            "sector_universe_provenance": manifest(
                "verified-sector-master-v1", as_of, expected_sector_count=5),
            "sector_price_evidence": manifest(
                "verified-sector-price-manifest-v1", as_of),
            "decision_time": DECISION_TIME,
        }

    def test_market_health_endpoint_synthetic_evidence(self):
        response = self.client.post("/v1/research/market-health",
                                    json=self._market_health_payload())
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "observed")
        self.assertTrue(body["caller_attested"])
        self.assertFalse(body["data_quality"]["production_data_claim"])
        self.assertIsNone(body["market_health"]["probability"])

    def test_market_health_endpoint_fail_closed(self):
        response = self.client.post("/v1/research/market-health",
                                    json=self._market_health_payload(full=False))
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["market_health"]["regime"], "unknown")
        self.assertEqual(body["market_health"]["trading_posture"],
                         "preserve_capital")

    def test_market_health_endpoint_rejects_bad_calendar(self):
        payload = self._market_health_payload()
        payload["session_calendar_evidence"] = []
        response = self.client.post("/v1/research/market-health",
                                    json=payload)
        self.assertEqual(response.status_code, 422)

    def test_trade_plan_endpoint(self):
        plan = {
            "entry_zone": {"low": "100", "high": "102"},
            "structural_stop": "95",
            "targets": [{"price": "130"}, {"price": "140"},
                        {"price": "150"}],
            "invalidation_conditions": ["close_below_stop"],
            "evidence": {"level_status": "inferred_chart_level",
                         "evidence_dates": ["2026-01-01"]},
        }
        response = self.client.post("/v1/research/trade-plan", json={
            "horizon": "swing", "plan": plan, "eligible": True,
            "cost_model": {"commission_pct": "0.1", "slippage_pct": "0.2"},
        })
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "plan_ready")
        self.assertTrue(body["research_only"])
        self.assertFalse(body["production_eligible"])

    def test_risk_gates_endpoint_fail_closed(self):
        response = self.client.post("/v1/research/risk-gates", json={
            "horizon": "swing", "evidence": {}})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertFalse(body["eligible"])
        self.assertTrue(body["hard_blocks"])

    def test_investment_review_endpoint_withheld_without_fundamentals(self):
        response = self.client.post("/v1/research/investment-review", json={
            "as_of_date": "2026-01-02",
            "as_of_timestamp": "2026-01-02T12:00:00+00:00",
            "snapshot": {"symbol": "NABIL"},
        })
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "withheld")
        self.assertEqual(body["action"], "NO_TRADE")


if __name__ == "__main__":
    unittest.main()

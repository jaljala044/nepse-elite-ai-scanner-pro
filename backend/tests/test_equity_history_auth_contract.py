"""BE16/BE17 authentication contract regressions for equity history APIs.

These tests prove the application-side contract only. Staging proxy header
forwarding and deployed entitlement configuration require separate runtime
evidence; no authentication bypass is introduced.
"""
import csv
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import main


class EquityHistoryAuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"NEPSE_PROXY_SECRET": "x" * 48})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(main.app)

    def test_candidate_history_requires_proxy_identity(self):
        response = self.client.get("/v1/research/candidate-history/NABIL")
        self.assertEqual(response.status_code, 401)

    def test_candidate_history_rejects_duplicate_identity_headers(self):
        response = self.client.get(
            "/v1/research/candidate-history/NABIL",
            headers=[
                ("x-nepse-proxy-secret", "x" * 48),
                ("x-nepse-subject", "research-user"),
                ("x-nepse-subject", "attacker"),
            ],
        )
        self.assertEqual(response.status_code, 401)

    def test_candidate_history_valid_identity_is_private_and_no_store(self):
        with tempfile.TemporaryDirectory() as td:
            universe = Path(td) / "universe.csv"
            with universe.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(
                    handle, fieldnames=["symbol", "security_id"]
                )
                writer.writeheader()
                writer.writerow({"symbol": "NABIL", "security_id": "131"})
            payload = {
                "status": "UNAVAILABLE",
                "symbol": "NABIL",
                "research_only": True,
                "production_eligible": False,
                "rows": [],
            }
            with patch.object(main, "_UNIVERSE_PATH", universe), patch.object(
                main._canonical_runtime, "research_history", return_value=payload
            ) as read_history:
                response = self.client.get(
                    "/v1/research/candidate-history/NABIL",
                    headers={
                        "x-nepse-proxy-secret": "x" * 48,
                        "x-nepse-subject": "research-user",
                    },
                )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), payload)
            self.assertIn("no-store", response.headers.get("cache-control", ""))
            read_history.assert_called_once_with("NABIL", "131")

    def test_candidate_policy_is_explicit_on_runtime_response(self):
        with tempfile.TemporaryDirectory() as td:
            universe = Path(td) / "universe.csv"
            universe.write_text("symbol,security_id\nNABIL,131\n", encoding="utf-8")
            payload = {"status": "RESEARCH_ONLY", "symbol": "NABIL", "rows": [],
                       "certified": False, "production_promotion_allowed": False,
                       "admitted_records": 0}
            with patch.object(main, "_UNIVERSE_PATH", universe), patch.object(
                main._canonical_runtime, "research_history", return_value=payload
            ):
                response = self.client.get("/v1/research/candidate-history/NABIL",
                    headers={"x-nepse-proxy-secret": "x" * 48,
                             "x-nepse-subject": "research-user"})
            self.assertEqual(response.status_code, 200)
            self.assertIs(response.json()["research_only"], True)
            self.assertIs(response.json()["production_eligible"], False)

    def test_history_and_intraday_chart_routes_fail_closed_without_identity(self):
        for path in (
            "/v1/research/historical/NABIL?decision_cutoff=2026-12-01T00:00:00Z",
            "/v1/research/intraday/NABIL",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 401)

    def test_authenticated_daily_chart_success_is_pit_bounded_and_no_store(self):
        from app import historical_reader
        payload = {
            "status": "RESEARCH_ONLY", "symbol": "NABIL",
            "rows": [{"date": "2026-12-01", "close": "500"}],
            "research_only": True, "certified": False,
            "production_eligible": False,
        }
        with patch.object(historical_reader, "read_daily", return_value=payload) as read:
            response = self.client.get(
                "/v1/research/historical/NABIL?decision_cutoff=2026-12-02T00:00:00Z",
                headers={
                    "x-nepse-proxy-secret": "x" * 48,
                    "x-nepse-subject": "research-user",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), payload)
        self.assertIn("no-store", response.headers.get("cache-control", ""))
        read.assert_called_once_with(
            "NABIL", start=None, end=None, generation_id=None,
            release_id=None, decision_cutoff="2026-12-02T00:00:00Z",
        )

    def test_authenticated_daily_chart_rejects_invalid_cutoff_and_withholds_missing(self):
        headers = {
            "x-nepse-proxy-secret": "x" * 48,
            "x-nepse-subject": "research-user",
        }
        invalid = self.client.get(
            "/v1/research/historical/NABIL?decision_cutoff=not-a-date",
            headers=headers,
        )
        self.assertEqual(invalid.status_code, 422)
        from app import historical_reader
        unavailable = {
            "status": "UNAVAILABLE", "symbol": "NABIL", "rows": [],
            "reasons": ["generation_not_available"],
            "research_only": True, "production_eligible": False,
        }
        with patch.object(historical_reader, "read_daily", return_value=unavailable):
            missing = self.client.get(
                "/v1/research/historical/NABIL?decision_cutoff=2026-12-02T00:00:00Z",
                headers=headers,
            )
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["status"], "UNAVAILABLE")
        self.assertIn("no-store", missing.headers.get("cache-control", ""))

    def test_authenticated_intraday_chart_success_uses_server_identity(self):
        import csv
        from pathlib import Path
        from app import agent7_candle_runtime
        with tempfile.TemporaryDirectory() as td:
            universe = Path(td) / "universe.csv"
            with universe.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=["symbol", "security_id"])
                writer.writeheader()
                writer.writerow({"symbol": "NABIL", "security_id": "131"})
            payload = {
                "status": "UNAVAILABLE", "symbol": "NABIL",
                "session_date": "2026-11-27", "interval": "5m",
                "rows": [], "research_only": True, "certified": False,
                "production_promotion_allowed": False, "admitted_records": 0,
            }
            with patch.object(main, "_UNIVERSE_PATH", universe), patch.object(
                agent7_candle_runtime, "report", return_value=payload
            ) as report:
                response = self.client.get(
                    "/v1/research/intraday/NABIL?session_date=2026-11-27&interval=5m",
                    headers={
                        "x-nepse-proxy-secret": "x" * 48,
                        "x-nepse-subject": "research-user",
                    },
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), payload)
        self.assertIn("no-store", response.headers.get("cache-control", ""))
        report.assert_called_once_with("NABIL", "131", "2026-11-27", "5m", "yonepse_tail")

    def test_authenticated_intraday_rejects_unknown_identity_and_unsupported_chart(self):
        import csv
        from pathlib import Path
        from app import agent7_candle_runtime
        headers = {
            "x-nepse-proxy-secret": "x" * 48,
            "x-nepse-subject": "research-user",
        }
        with tempfile.TemporaryDirectory() as td:
            universe = Path(td) / "universe.csv"
            with universe.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=["symbol", "security_id"])
                writer.writeheader()
                writer.writerow({"symbol": "NABIL", "security_id": "131"})
            with patch.object(main, "_UNIVERSE_PATH", universe):
                unknown = self.client.get("/v1/research/intraday/NOPE", headers=headers)
                self.assertEqual(unknown.status_code, 404)
                unsupported = self.client.get(
                    "/v1/research/intraday/NABIL?interval=1m",
                    headers=headers,
                )
        self.assertEqual(unsupported.status_code, 200)
        self.assertEqual(unsupported.json()["status"], "UNAVAILABLE")
        self.assertIn("unsupported_interval", unsupported.json()["reasons"])
        self.assertFalse(unsupported.json()["production_promotion_allowed"])
        self.assertIn("no-store", unsupported.headers.get("cache-control", ""))

    def test_six_equity_tab_backend_routes_are_registered(self):
        routes = {(route.path, method) for route in main.app.routes
                  for method in (getattr(route, "methods", None) or set())}
        required = {
            ("/v1/research/candidate-history/{symbol}", "GET"),
            ("/v1/research/historical/{symbol}", "GET"),
            ("/v1/research/horizon-screen", "POST"),
            ("/v1/scan", "POST"),
            ("/v1/research/sector-rotation", "POST"),
            ("/v1/market-health", "GET"),
            ("/v1/research/financial-overview", "GET"),
            ("/v1/research/financial-evidence", "GET"),
            ("/v1/research/broker-overview", "GET"),
            ("/v1/research/broker-flows", "GET"),
            ("/v1/live/floorsheet/{symbol}", "GET"),
        }
        self.assertTrue(required.issubset(routes), required - routes)

    def test_horizon_screen_returns_four_independent_fail_closed_contracts(self):
        from app.v31_orchestrator import HORIZONS
        response = self.client.post(
            "/v1/research/horizon-screen",
            json={"decision_time": "2026-12-02T10:00:00+05:45",
                  "candidates": {"NABIL": {}}},
            headers={
                "x-nepse-proxy-secret": "x" * 48,
                "x-nepse-subject": "research-user",
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["symbols_evaluated"], 1)
        self.assertEqual(set(body["per_symbol"]["NABIL"]["horizons"]), set(HORIZONS))
        self.assertEqual(set(HORIZONS), {"t_plus_2", "swing", "positional", "investment"})
        self.assertTrue(body["per_symbol"]["NABIL"]["independent_horizon_evaluation"])
        self.assertFalse(body["per_symbol"]["NABIL"]["recommendation_copied_across_horizons"])
        self.assertFalse(body["production_eligible"])
        self.assertIsNone(body["probability"])
        for horizon in HORIZONS:
            item = body["per_symbol"]["NABIL"]["horizons"][horizon]
            self.assertEqual(item["status"], "withheld")
            self.assertEqual(item["horizon_action"], "UNKNOWN")
            self.assertIsNone(item["probability"])
            self.assertTrue(item["research_only"])
            self.assertFalse(item["production_eligible"])

    def test_financial_fields_keep_units_and_unavailable_reasons(self):
        from app import financial_dashboard as fd
        data = fd.financial_overview("SYMBOL_DOES_NOT_EXIST")
        self.assertFalse(data["production_eligible"])
        self.assertEqual(data["fundamentals"]["status"], "UNAVAILABLE")
        self.assertEqual(data["valuation"]["status"], "UNAVAILABLE")
        self.assertTrue(data["fundamentals"]["reason"])
        self.assertTrue(data["valuation"]["reason"])

    def test_floorsheet_contract_preserves_duplicate_and_amount_exceptions(self):
        from decimal import Decimal
        from app.floorsheet_contract import FloorsheetContract, reconcile_floorsheet_rows
        digest = "a" * 64
        def row(contract, amount):
            return FloorsheetContract(
                source_id="source-a", source_payload_sha256=digest,
                source_row_number=1, trade_date="2026-12-01",
                contract_id=contract, symbol="NABIL",
                buyer_broker_code="1", seller_broker_code="2",
                quantity=Decimal("10"), rate=Decimal("500"),
                amount=Decimal(amount),
            )
        result = reconcile_floorsheet_rows([row("C1", "5000"), row("C1", "5000"), row("C2", "1")])
        self.assertEqual(result["input_rows"], 3)
        self.assertEqual(result["output_rows"], 3)
        self.assertEqual(result["rows_discarded"], 0)
        self.assertEqual(result["counts"]["exact_duplicate"], 2)
        self.assertEqual(result["counts"]["amount_reconciliation_exception"], 1)
        self.assertTrue(result["rows"][2]["amount_reconciliation_exception"])

    def test_sector_evidence_conflicts_and_future_records_are_withheld(self):
        from app.sector_evidence_reconciliation import reconcile_sector_evidence
        base = {
            "symbol": "NABIL", "sector_code": "BANK", "source_id": "s1",
            "publisher_id": "p1", "source_class": "secondary_publisher",
            "payload_sha256": "a" * 64, "source_record_ref": "page:1",
            "captured_at": "2026-12-01T10:00:00Z",
            "available_at": "2026-12-01T10:01:00Z",
            "effective_from": "2026-01-01", "effective_to": None,
        }
        conflict = {**base, "sector_code": "HYDRO", "source_id": "s2",
                    "publisher_id": "p2", "payload_sha256": "b" * 64,
                    "source_record_ref": "page:2"}
        result = reconcile_sector_evidence(
            [base, conflict], symbols=["NABIL"],
            allowed_sector_codes={"BANK", "HYDRO"},
            as_of_date="2026-12-01", decision_time="2026-12-01T12:00:00Z",
        )
        item = result["results"]["NABIL"]
        self.assertEqual(item["status"], "conflicting_sources")
        self.assertIsNone(item["sector_code"])
        self.assertFalse(result["admission_allowed"])
        future = {**base, "source_id": "s2", "publisher_id": "p2",
                  "payload_sha256": "b" * 64, "source_record_ref": "page:2",
                  "captured_at": "2026-12-02T10:00:00Z",
                  "available_at": "2026-12-02T10:01:00Z"}
        bounded = reconcile_sector_evidence(
            [base, future], symbols=["NABIL"],
            allowed_sector_codes={"BANK", "HYDRO"},
            as_of_date="2026-12-01", decision_time="2026-12-01T12:00:00Z",
        )
        self.assertEqual(bounded["results"]["NABIL"]["status"], "single_source_only")
        self.assertFalse(bounded["admission_allowed"])

    def test_live_quote_preserves_upstream_timestamp_and_marks_stale_data(self):
        from datetime import datetime, timedelta
        from app import live_market
        old = (datetime.now(live_market.NPT) - timedelta(hours=2)).isoformat()
        with patch.object(live_market, "_symbol_maps", return_value=({"NABIL": 131}, {})), patch.object(
            live_market, "_payload", return_value={"status": "ok", "data": [
                {"symbol": "NABIL", "ltp": 500, "last_updated": old}
            ]}
        ), patch.object(live_market, "floorsheet_dates", return_value=[]):
            result = live_market.live_quote("NABIL")
        self.assertEqual(result["intraday"]["last_updated"], old)
        self.assertTrue(result["freshness"]["stale"])
        self.assertGreaterEqual(result["freshness"]["age_seconds"], 7199)
        self.assertEqual(result["data_class"], "live_provisional")
        self.assertFalse(result["certified"])
        self.assertFalse(result["production_recommendations_enabled"])

    def test_live_quote_malformed_timestamp_is_stale_not_fresh(self):
        from app import live_market
        with patch.object(live_market, "_symbol_maps", return_value=({"NABIL": 131}, {})), patch.object(
            live_market, "_payload", return_value={"status": "ok", "data": [
                {"symbol": "NABIL", "ltp": 500, "last_updated": "not-a-timestamp"}
            ]}
        ), patch.object(live_market, "floorsheet_dates", return_value=[]):
            result = live_market.live_quote("NABIL")
        self.assertTrue(result["freshness"]["stale"])
        self.assertIsNone(result["freshness"]["age_seconds"])
        self.assertEqual(result["freshness"]["last_updated"], "not-a-timestamp")

    def test_floorsheet_distinguishes_unknown_symbol_missing_session_and_empty_data(self):
        from app import live_market
        with patch.object(live_market, "_symbol_maps", return_value=({}, {})):
            unknown = live_market.live_floorsheet("NABIL")
        self.assertEqual(unknown["status"], "unavailable")
        self.assertEqual(unknown["reason"], "symbol_not_in_lookup")
        with patch.object(live_market, "_symbol_maps", return_value=({"NABIL": 131}, {})), patch.object(
            live_market, "floorsheet_dates", return_value=["2026-12-01"]
        ):
            absent = live_market.live_floorsheet("NABIL", "2026-12-02")
        self.assertEqual(absent["reason"], "session_not_available")
        with patch.object(live_market, "_symbol_maps", return_value=({"NABIL": 131}, {})), patch.object(
            live_market, "floorsheet_dates", return_value=["2026-12-01"]
        ), patch.object(live_market, "_floor_for_date", return_value=({"transactions": []}, None)):
            empty = live_market.live_floorsheet("NABIL", "2026-12-01")
        self.assertEqual(empty["reason"], "empty_floorsheet")
        self.assertFalse(empty["certified"])
        self.assertFalse(empty["production_recommendations_enabled"])

    def test_sector_rotation_excludes_forming_benchmark_record(self):
        from tests.test_verified_sector_rotation import fixture
        from app.verified_sector_rotation import build_verified_sector_rotation
        dates, members, membership, stocks, benchmark = fixture()
        benchmark[-1]["finality_status"] = "forming"
        result = build_verified_sector_rotation(
            stocks, benchmark,
            expected_sector_members=members,
            sector_membership=membership,
            verified_session_dates=dates,
            decision_time="2026-11-26T18:00:00+05:45",
        )
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["reason"], "nepse_benchmark_missing_exact_sessions")
        self.assertEqual(result["excluded_rows"]["benchmark"]["unverified"], 1)
        self.assertFalse(result["signals_enabled"])

    def test_fundamental_unit_is_preserved_without_inferred_scaling(self):
        from app.financial_dashboard import _fundamentals_view
        record = {
            "symbol": "NABIL",
            "available_at": "2026-12-02T04:00:00Z",
            "payload": {
                "symbol": "NABIL",
                "metrics": {"total_assets": 1234567.0},
                "unit": "Rs. '000",
                "unit_normalization_factor": None,
                "unit_hint": None,
                "figures_basis": "quarterly_cumulative_as_reported",
            },
        }
        view = _fundamentals_view(record)
        self.assertIsNone(view["unit"])
        self.assertEqual(view["unit_status"], "unverified_or_missing_source_unit")
        self.assertIsNone(view["unit_normalization_factor"])
        self.assertEqual(view["metrics"]["total_assets"], 1234567.0)
        self.assertEqual(view["figures_basis"], "quarterly_cumulative_as_reported")
        unknown = _fundamentals_view({
            "symbol": "NABIL", "payload": {"metrics": {"total_assets": 1}}
        })
        self.assertEqual(unknown["unit_status"], "unverified_or_missing_source_unit")
        self.assertIsNone(unknown["unit"])


if __name__ == "__main__":
    unittest.main()

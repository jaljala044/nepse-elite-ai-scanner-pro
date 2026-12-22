import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("NEPSE_PORTFOLIO_DB", "")

from app import portfolio_service as service
from app import portfolio_analytics as analytics
from app import temporal_registry
from datetime import date, datetime, timezone
from app import portfolio_evidence as evidence

# PORTFOLIO_TEST_CLOCK_FIX: keep evidence-freshness fixtures deterministic.
_TEST_EVIDENCE_NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
_ORIGINAL_EVIDENCE_NOW = None

def setUpModule():
    global _ORIGINAL_EVIDENCE_NOW
    _ORIGINAL_EVIDENCE_NOW = evidence._now
    evidence._now = lambda: _TEST_EVIDENCE_NOW

def tearDownModule():
    evidence._now = _ORIGINAL_EVIDENCE_NOW



class PortfolioAnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "portfolios.sqlite3"
        os.environ["NEPSE_PORTFOLIO_DB"] = str(self.db)
        self.owner = "owner-a"
        self.other = "owner-b"
        self.p = service.create_portfolio(self.owner, "Core")
        pid = self.p["id"]
        service.add_transaction(self.owner, pid, symbol="NABIL", side="BUY",
                                quantity=10, price="100", fees="10",
                                trade_date="2026-01-10")
        service.add_transaction(self.owner, pid, symbol="NABIL", side="BUY",
                                quantity=10, price="200", fees="0",
                                trade_date="2026-03-01")
        service.add_transaction(self.owner, pid, symbol="HAL", side="BUY",
                                quantity=5, price="50", fees="0",
                                trade_date="2026-06-01")
        service.add_transaction(self.owner, pid, symbol="NABIL", side="SELL",
                                quantity=5, price="300", fees="0",
                                trade_date="2026-09-01")
        self.pid = pid

    def tearDown(self):
        os.environ["NEPSE_PORTFOLIO_DB"] = ""
        self.tmp.cleanup()

    def test_dashboard_aggregates_and_concentration(self):
        dash = analytics.portfolio_dashboard(self.owner, self.pid)
        self.assertIsNotNone(dash)
        self.assertEqual(dash["totals"]["position_count"], 2)
        self.assertEqual(dash["totals"]["transaction_count"], 4)
        # NABIL: buys 10@100+10f, 10@200; sell 5 avg-cost -> quantity 15
        positions = {p["symbol"]: p for p in dash["positions"]}
        self.assertEqual(positions["NABIL"]["quantity"], "15")
        self.assertEqual(positions["HAL"]["quantity"], "5")
        self.assertEqual(dash["concentration"]["concentration_label"],
                         "highly_concentrated_cost_basis")
        self.assertIsNotNone(dash["concentration"]["hhi"])
        self.assertEqual(dash["sector_exposure"]["status"],
                         "unavailable_no_verified_sector_membership")
        self.assertIsNone(dash["recommendation"])

    def test_dashboard_sector_map_supplied(self):
        dash = analytics.portfolio_dashboard(
            self.owner, self.pid, sector_map={"NABIL": "Banking", "HAL": "Banking"})
        self.assertEqual(dash["sector_exposure"]["status"], "available")
        self.assertEqual(set(dash["sector_exposure"]["weights"]), {"Banking"})

    @staticmethod
    def _provider(mapping):
        def provide(eid):
            return mapping.get(eid)
        return provide

    @staticmethod
    def _master(*symbols):
        return [temporal_registry.SecurityMasterRecord(
            security_id=f"SEC-{sym}", symbol=sym, instrument_type="equity",
            status="active", valid_from=date(2020, 1, 1), valid_to=None,
            evidence_id="master-ev", evidence_tier="primary_nepse_notice",
            stable_id_verified=True, effective_date_verified=True)
            for sym in symbols]

    @classmethod
    def _ekwargs(cls, *symbols):
        return {"quarantine_keys": None,
                "security_master": cls._master(*(symbols or ("NABIL", "HAL", "OTHER")))}

    @staticmethod
    def _ohlcv(symbol, close, session="2026-11-28", status="verified",
               finality="final", record_id="rec-1"):
        return {"record_id": record_id, "record_type": "ohlcv", "symbol": symbol,
                "session_date": session, "close": close,
                "available_at": "2026-11-28T10:00:00+00:00",
                "source_validation_status": status, "finality_status": finality,
                "source_id": "src-1", "fetch_id": "f-1",
                "source_payload_sha256": "a" * 64,
                "rights_status": "approved"}

    def test_valuation_only_from_verified_marks(self):
        marks = {"NABIL": "ev-nabil", "HAL": "ev-hal"}
        provider = self._provider({
            "ev-nabil": self._ohlcv("NABIL", "250", record_id="rec-nabil"),
            "ev-hal": self._ohlcv("HAL", "60", status="review_required",
                                  finality="provisional", record_id="rec-hal"),
        })
        dash = analytics.portfolio_dashboard(self.owner, self.pid, marks=marks,
                                             record_provider=provider,
                                             as_of="2026-11-30",
                                             **self._ekwargs())
        positions = {p["symbol"]: p for p in dash["positions"]}
        self.assertEqual(positions["NABIL"]["valuation_status"], "verified_mark_supplied")
        self.assertEqual(positions["NABIL"]["valuation_evidence_id"], "rec-nabil")
        self.assertEqual(positions["NABIL"]["valuation_source_id"], "src-1")
        self.assertEqual(positions["NABIL"]["market_value"], "3750")
        self.assertEqual(positions["HAL"]["valuation_status"], "price_not_supplied")
        self.assertIsNone(positions["HAL"]["market_value"])
        self.assertEqual(dash["totals"]["valuation_coverage"], "1/2")

    def test_holding_period_classification(self):
        dash = analytics.portfolio_dashboard(self.owner, self.pid, as_of="2026-11-30")
        positions = {p["symbol"]: p for p in dash["positions"]}
        # NABIL first trade 2026-01-10 -> ~324 days -> positional_term
        self.assertEqual(positions["NABIL"]["holding_period"], "positional_term")
        self.assertEqual(positions["NABIL"]["first_trade_date"], "2026-01-10")

    def test_holding_analysis_and_position_sizing(self):
        analysis = analytics.holding_analysis(self.owner, self.pid, "nabil")
        self.assertEqual(analysis["status"], "recorded_position")
        self.assertIsNone(analysis["recommendation"])
        missing = analytics.holding_analysis(self.owner, self.pid, "XXXX")
        self.assertEqual(missing["status"], "no_recorded_position")
        # sizing without price -> unavailable
        sizing = analytics.position_sizing(self.owner, self.pid, "NABIL",
                                           target_weight="0.5")
        self.assertEqual(sizing["status"], "unavailable_no_verified_price")
        self.assertIsNone(sizing["suggested_quantity"])
        provider = self._provider({"ev-9": self._ohlcv("NABIL", "250", record_id="rec-9")})
        # unknown evidence id -> unresolved
        bad = analytics.position_sizing(self.owner, self.pid, "NABIL",
                                        target_weight="0.5", evidence_id="bogus",
                                        record_provider=provider,
                                        **self._ekwargs())
        self.assertEqual(bad["status"], "unavailable_evidence_unresolved")
        self.assertEqual(bad["reason"], "unknown_evidence_id")
        # caller-supplied scenario price stays hypothetical
        hypo = analytics.position_sizing(self.owner, self.pid, "NABIL",
                                         target_weight="0.5", scenario_price="250")
        self.assertEqual(hypo["status"], "hypothetical_simulation_not_verified")
        # resolved verified price -> review-only suggestion
        good = analytics.position_sizing(self.owner, self.pid, "NABIL",
                                         target_weight="0.9", evidence_id="ev-9",
                                         record_provider=provider,
                                         **self._ekwargs())
        self.assertEqual(good["status"], "verified_price_resolved_review_only")
        self.assertIsNotNone(good["suggested_quantity"])
        self.assertEqual(good["price_evidence_id"], "rec-9")

    def test_owner_isolation(self):
        self.assertIsNone(analytics.portfolio_dashboard(self.other, self.pid))
        self.assertIsNone(analytics.holding_analysis(self.other, self.pid, "NABIL"))
        with self.assertRaises(LookupError):
            analytics.set_holding_plan(self.other, self.pid, "NABIL", {})

    def test_holding_plan_roundtrip_and_validation(self):
        plan = {"horizon": "long_term", "risk_preference": "balanced",
                "thesis": "test", "assumptions": ["a"],
                "scenarios": [{"action": "hold", "condition": "above entry",
                               "target_level": "300", "downside_level": "150"}]}
        saved = analytics.set_holding_plan(self.owner, self.pid, "NABIL", plan)
        self.assertEqual(saved["plan"]["scenarios"][0]["action"], "hold")
        loaded = analytics.get_holding_plan(self.owner, self.pid, "NABIL")
        self.assertEqual(loaded["plan"]["thesis"], "test")
        with self.assertRaises(ValueError):
            analytics.set_holding_plan(self.owner, self.pid, "NABIL",
                                       {"scenarios": [{"action": "yolo"}]})
        with self.assertRaises(ValueError):
            analytics.set_holding_plan(self.owner, self.pid, "NABIL",
                                       {"horizon": "bogus"})

    def test_alert_lifecycle_concentration(self):
        alert = analytics.create_alert(self.owner, self.pid,
                                       alert_type="concentration", symbol="NABIL",
                                       params={"threshold": "0.5", "cooldown_minutes": 60})
        self.assertEqual(alert["state"], "active")
        result = analytics.evaluate_alerts(self.owner, self.pid)
        conc = next(r for r in result["results"] if r["alert_type"] == "concentration")
        self.assertEqual(conc["status"], "triggered")
        self.assertIsNotNone(conc["event_id"])
        # cooldown suppresses immediate retrigger
        again = analytics.evaluate_alerts(self.owner, self.pid)
        conc2 = next(r for r in again["results"] if r["alert_type"] == "concentration")
        self.assertEqual(conc2["status"], "cooldown")
        # history + acknowledge
        history = analytics.alert_history(self.owner, self.pid, alert_id=alert["id"])
        self.assertTrue(any(e["evaluation"] == "triggered" for e in history))
        event = next(e for e in history if e["evaluation"] == "triggered")
        ack = analytics.acknowledge_event(self.owner, event["id"])
        self.assertIsNotNone(ack["acknowledged_at"])
        # state transitions owner-scoped
        paused = analytics.set_alert_state(self.owner, alert["id"], "paused")
        self.assertEqual(paused["state"], "paused")
        result2 = analytics.evaluate_alerts(self.owner, self.pid)
        self.assertEqual(result2["results"], [])
        self.assertIsNone(analytics.set_alert_state(self.other, alert["id"], "active"))

    def test_price_alert_requires_verified_marks(self):
        alert = analytics.create_alert(self.owner, self.pid,
                                       alert_type="target", symbol="NABIL",
                                       params={"level": "200"})
        # no marks -> unavailable, never fires
        result = analytics.evaluate_alerts(self.owner, self.pid)
        tgt = next(r for r in result["results"] if r["alert_type"] == "target")
        self.assertEqual(tgt["status"], "unavailable")
        self.assertIsNone(tgt["event_id"])
        # forged verified flag with no resolvable evidence -> still unavailable
        result = analytics.evaluate_alerts(
            self.owner, self.pid,
            marks={"NABIL": {"price": "500", "as_of": "2026-11-30",
                             "evidence_id": "invented", "verified": True}})
        tgt = next(r for r in result["results"] if r["alert_type"] == "target")
        self.assertEqual(tgt["status"], "unavailable")
        # wrong-security evidence -> unresolved -> unavailable
        provider_wrong = self._provider({
            "ev-wrong": self._ohlcv("OTHER", "500", record_id="rec-wrong")})
        result = analytics.evaluate_alerts(
            self.owner, self.pid, marks={"NABIL": "ev-wrong"},
            record_provider=provider_wrong, as_of="2026-11-30",
            **self._ekwargs())
        tgt = next(r for r in result["results"] if r["alert_type"] == "target")
        self.assertEqual(tgt["status"], "unavailable")
        # resolved verified mark above level -> triggered
        provider = self._provider({
            "ev-high": self._ohlcv("NABIL", "500", record_id="rec-high"),
            "ev-low": self._ohlcv("NABIL", "100", record_id="rec-low")})
        result = analytics.evaluate_alerts(
            self.owner, self.pid, marks={"NABIL": "ev-high"},
            record_provider=provider, as_of="2026-11-30",
            **self._ekwargs())
        tgt = next(r for r in result["results"] if r["alert_type"] == "target")
        self.assertEqual(tgt["status"], "triggered")
        # resolved verified mark below level -> clear
        result = analytics.evaluate_alerts(
            self.owner, self.pid, marks={"NABIL": "ev-low"},
            record_provider=provider, as_of="2026-11-30",
            **self._ekwargs())
        tgt = next(r for r in result["results"] if r["alert_type"] == "target")
        self.assertEqual(tgt["status"], "clear")

    def test_breakout_requires_prior_verified_observation(self):
        alert = analytics.create_alert(
            self.owner, self.pid, alert_type="breakout", symbol="NABIL",
            params={"reference_level": "200", "prior_evidence_id": "ev-prior"})
        provider = self._provider({
            "ev-prior": self._ohlcv("NABIL", "150", session="2026-11-27",
                                    record_id="rec-prior"),
            "ev-cur": self._ohlcv("NABIL", "250", record_id="rec-cur"),
            "ev-high-prior": self._ohlcv("NABIL", "250", session="2026-11-27",
                                         record_id="rec-hp"),
        })
        # unresolved prior observation -> unavailable, never fires
        result = analytics.evaluate_alerts(
            self.owner, self.pid, marks={"NABIL": "ev-cur"},
            as_of="2026-11-30", record_provider=provider, **self._ekwargs())
        bo = next(r for r in result["results"] if r["alert_type"] == "breakout")
        self.assertEqual(bo["status"], "triggered")
        self.assertEqual(bo["payload"]["prior_price"], "150")
        # prior already above reference -> clear, not a new crossing
        analytics.set_alert_state(self.owner, alert["id"], "paused")
        alert2 = analytics.create_alert(
            self.owner, self.pid, alert_type="breakout", symbol="NABIL",
            params={"reference_level": "200", "prior_evidence_id": "ev-high-prior"})
        result = analytics.evaluate_alerts(
            self.owner, self.pid, marks={"NABIL": "ev-cur"},
            as_of="2026-11-30", record_provider=provider, **self._ekwargs())
        bo2 = next(r for r in result["results"]
                   if r["alert_id"] == alert2["id"])
        self.assertEqual(bo2["status"], "clear")
        self.assertEqual(bo2["payload"]["crossing"], "already_above_reference")

    def test_alert_validation(self):
        with self.assertRaises(ValueError):
            analytics.create_alert(self.owner, self.pid, alert_type="bogus")
        with self.assertRaises(ValueError):
            analytics.create_alert(self.owner, self.pid, alert_type="target")
        with self.assertRaises(ValueError):
            analytics.create_alert(self.owner, self.pid, alert_type="concentration",
                                   symbol="NABIL", params={"threshold": "1.5"})
        with self.assertRaises(LookupError):
            analytics.create_alert(self.other, self.pid, alert_type="data_quality")

    def test_data_staleness_and_quality_alerts(self):
        analytics.create_alert(self.owner, self.pid, alert_type="data_staleness",
                               params={"max_age_days": 30})
        analytics.create_alert(self.owner, self.pid, alert_type="data_quality")
        result = analytics.evaluate_alerts(self.owner, self.pid, as_of="2026-11-30")
        statuses = {r["alert_type"]: r["status"] for r in result["results"]}
        # last trade 2026-09-01 -> ~90 days stale -> triggered
        self.assertEqual(statuses["data_staleness"], "triggered")
        self.assertEqual(statuses["data_quality"], "clear")

    def test_export_csv_and_report(self):
        tx_csv = analytics.export_transactions_csv(self.owner, self.pid)
        self.assertIn("NABIL", tx_csv)
        self.assertIn("BUY", tx_csv)
        pos_csv = analytics.export_positions_csv(self.owner, self.pid)
        self.assertIn("cost_basis", pos_csv)
        self.assertIsNone(analytics.export_transactions_csv(self.other, self.pid))
        report = analytics.portfolio_report(self.owner, self.pid)
        self.assertEqual(report["production_eligible"], False)
        self.assertIsNone(report["recommendation"])
        self.assertTrue(any("UNKNOWN" in c or "unverified" in c.lower()
                            for c in report["caveats"]))
        self.assertIsNone(analytics.portfolio_report(self.other, self.pid))


if __name__ == "__main__":
    unittest.main()

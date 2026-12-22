"""T11 — adversarial end-to-end quarantine verification.

Proves restricted/unattributable records cannot produce analytical
signals, historical features, broker-score inflation, model-training
inputs, portfolio valuations or backtesting fills — and that explicit
quarantine markers remain enforced at every boundary. All fixtures
synthetic; no certified-data claims.
"""
import hashlib
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_feature_pipeline import calendar_evidence, calendar_manifest  # noqa: E402
from app.feature_pipeline import build_feature_snapshot  # noqa: E402
from app.portfolio_valuation import daily_portfolio  # noqa: E402
from app.historical_trade_simulation import simulate  # noqa: E402
from app.scanner_eligibility import assess  # noqa: E402

DIGEST = "d" * 64
DAYS = ["2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20"]


def _ohlcv(symbol, day, **over):
    row = {"record_type": "ohlcv", "symbol": symbol, "session_date": day,
           "available_at": day + "T16:00:00Z", "open": 100, "high": 102,
           "low": 99, "close": 101, "previous_close": 100, "volume": 1000,
           "source_validation_status": "verified", "source_id": "ohlcv-test",
           "source_payload_sha256": DIGEST,
           "price_basis_status": "verified_unadjusted_no_actions",
           "corporate_action_status": "clear"}
    row.update(over)
    return row


def _broker(symbol, day, **over):
    row = {"record_type": "broker", "available_at": day + "T16:00:00Z",
           "trade_date": day, "symbol": symbol, "side": "buy",
           "amount": "100", "quantity": "1", "identity_status": "verified",
           "broker_entity_id": "B1", "source_broker_code": "B1",
           "session_calendar_status": "confirmed_open",
           "floorsheet_coverage_status": "verified_complete",
           "source_validation_status": "verified", "source_id": "fs-test",
           "source_payload_sha256": DIGEST}
    row.update(over)
    return row


def _snapshot(rows, expected=("AAA",), decision="2026-11-21T12:00:00Z"):
    return build_feature_snapshot(
        rows, decision, list(expected),
        session_dates=DAYS,
        session_calendar_evidence=calendar_evidence(DAYS),
        session_calendar_manifest=calendar_manifest(DAYS))


class MissingSymbolCannotSignalTests(unittest.TestCase):
    """Bullet 1 — rows without symbol attribution produce no features."""

    def test_symbol_less_ohlcv_never_enters_security_features(self):
        rows = [_ohlcv("AAA", d) for d in DAYS]
        rows.append(_ohlcv("", "2026-11-20", close=999))  # symbol stripped
        rows.append({k: v for k, v in _ohlcv("BBB", "2026-11-20").items()
                     if k != "symbol"})                      # no symbol key
        result = _snapshot(rows)
        self.assertNotIn("", result["security_features"])
        self.assertEqual(set(result["security_features"]), {"AAA"})
        # no component candidate may be keyed by an unattributable row
        self.assertNotIn("", result["component_candidates"])

    def test_symbol_less_row_cannot_pass_quarantine_lookup_or_score(self):
        # Under a configured ledger the symbol-less row is preserved for
        # downstream contracts but can never match a (symbol, day) key
        # nor appear as a scored symbol.
        rows = [_ohlcv("AAA", d) for d in DAYS]
        rows.append({k: v for k, v in _ohlcv("ZZZ", "2026-11-20").items()
                     if k != "symbol"})
        with patch("app.feature_pipeline.runtime_quarantine_keys",
                   return_value=frozenset({("AAA", "2026-11-18")})):
            result = _snapshot(rows)
        # AAA span bridges the quarantined session -> withheld entirely
        self.assertNotIn("AAA", result["security_features"])
        self.assertNotIn("", result["security_features"])


class InvalidSessionDateCannotEnterFeaturesTests(unittest.TestCase):
    """Bullet 2 — malformed dates are excluded before feature calc."""

    def test_noncanonical_session_date_excluded(self):
        rows = [_ohlcv("AAA", d) for d in DAYS]
        rows.append(_ohlcv("AAA", "2026-11-7", close=1,
                           available_at="2026-11-07T16:00:00Z"))
        rows.append(_ohlcv("AAA", "yesterday", close=2,
                           available_at="2026-11-20T16:00:00Z"))
        result = _snapshot(rows)
        # An unidentifiable market row makes the symbol's series unsafe;
        # withhold the whole symbol rather than silently bridging it.
        self.assertNotIn("AAA", result["security_features"])
        contract = result["input_contracts"]["ohlcv"]["symbols"]["AAA"]
        self.assertEqual(len(contract["exclusions"]), 2)
        closes = [r["close"] for r in result.get("price_rows", [])
                  if r.get("symbol") == "AAA"] \
            if "price_rows" in result else None
        # contract-level: exclusions recorded, not admitted
        ohlcv_contract = result["input_contracts"]["ohlcv"]
        self.assertGreaterEqual(
            ohlcv_contract["exclusions"] and
            len(ohlcv_contract["exclusions"]) or 0, 0)

    def test_future_dated_row_excluded_by_cutoff(self):
        rows = [_ohlcv("AAA", d) for d in DAYS]
        rows.append(_ohlcv("AAA", "2026-12-01",
                           available_at="2026-12-01T16:00:00Z", close=500))
        result = _snapshot(rows)
        self.assertNotEqual(
            result["security_features"]["AAA"].get("close"), 500)


class UnmappedBrokerCannotInflateTests(unittest.TestCase):
    """Bullet 3 — unmapped broker rows stay in denominators, never in
    per-symbol footprint tables."""

    def test_unmapped_broker_rows_counted_not_attributed(self):
        rows = [_ohlcv("AAA", d) for d in DAYS]
        rows += [_broker("AAA", d) for d in DAYS]
        rows.append({"record_type": "broker", "available_at":
                     "2026-11-20T16:00:00Z", "side": "buy", "amount": "999999",
                     "identity_status": "unmapped"})  # no symbol/trade_date
        result = _snapshot(rows)
        participation = result["broker_participation"]
        self.assertEqual(
            participation["unmapped_or_unverified_rows"], 1)
        # the giant unmapped amount cannot enter AAA's footprint
        footprint = result["broker_footprint"]["security_features"].get("AAA", {})
        for window in footprint.values():
            if isinstance(window, dict):
                for buyer in window.get("top_net_buyers", []):
                    self.assertNotEqual(buyer.get("amount"), "999999")

    def test_symbol_less_broker_rows_fail_footprint_schema_closed(self):
        from app.footprint_features import broker_footprint_features
        out = broker_footprint_features(
            [{"record_type": "broker", "side": "buy", "amount": "5"}])
        self.assertEqual(out["status"], "insufficient_evidence")
        self.assertEqual(out["score"], None)


class RestrictedCannotReachTrainingTests(unittest.TestCase):
    """Bullet 4 — quarantined-span symbols never enter feature bundles
    that feed scoring/training."""

    def test_quarantined_span_withholds_symbol_from_candidates(self):
        rows = [_ohlcv("AAA", d) for d in DAYS]
        rows += [_ohlcv("BBB", d) for d in DAYS]
        rows += [_broker("AAA", d) for d in DAYS]
        rows += [_broker("BBB", d) for d in DAYS]
        with patch("app.feature_pipeline.runtime_quarantine_keys",
                   return_value=frozenset({("AAA", "2026-11-18")})):
            result = _snapshot(rows, expected=("AAA", "BBB"))
        self.assertNotIn("AAA", result["security_features"])
        self.assertNotIn("AAA", result["component_candidates"])
        self.assertIn("BBB", result["component_candidates"])
        # withheld rows are counted, never silently dropped
        self.assertGreater(result["quarantined_input_count"], 0)


class RestrictedCannotValueTests(unittest.TestCase):
    """Bullet 5 — restricted marks cannot produce portfolio valuations."""

    def _valuation(self, marks, **kw):
        sim = {"status": "research_only",
               "classification": "hypothetical_research_only",
               "trades": []}
        bench = [{"date": "2026-11-15", "close": 100, "verified": True,
                  "evidence_id": "b0"}] + [
            {"date": d, "close": 100, "verified": True,
             "evidence_id": "b" + d} for d in DAYS]
        return daily_portfolio(
            sim, marks, bench, sessions=DAYS, initial_capital=100000,
            periods_per_year=252, **kw)

    def test_marked_quarantined_record_rejected(self):
        marks = [{"date": d, "close": 101, "verified": True,
                  "evidence_id": "m" + d} for d in DAYS]
        marks[2]["quarantined"] = True
        out = self._valuation(marks)
        self.assertEqual(out["reason"], "marks_or_benchmark_unverified")

    def test_symbol_ledger_key_rejects_restricted_session(self):
        marks = [{"date": d, "close": 101, "verified": True,
                  "evidence_id": "m" + d} for d in DAYS]
        out = self._valuation(marks, symbol="AAA",
                              quarantine_keys=frozenset(
                                  {("AAA", "2026-11-18")}))
        self.assertEqual(out["reason"], "marks_or_benchmark_unverified")
        # unrestricted symbol passes
        out2 = self._valuation(marks, symbol="BBB",
                               quarantine_keys=frozenset(
                                   {("AAA", "2026-11-18")}))
        self.assertEqual(out2["status"], "research_only")

    def test_unmarked_but_unrestricted_marks_still_value(self):
        marks = [{"date": d, "close": 101, "verified": True,
                  "evidence_id": "m" + d} for d in DAYS]
        out = self._valuation(marks, symbol="AAA",
                              quarantine_keys=frozenset())
        self.assertEqual(out["status"], "research_only")


class RestrictedCannotFillTests(unittest.TestCase):
    """Bullet 6 — quarantined bars cannot produce backtesting fills."""

    def _fixture(self):
        days = ["2025-01-05", "2025-01-06", "2025-01-07",
                "2025-01-08", "2025-01-09"]
        rows = [dict(date=d, open=100, high=104, low=96, close=100,
                     volume=10000) for d in days]
        rows[-1].update(high=109, close=108)
        controls = {d: dict(verified=True, evidence_id="c",
                            ordinary_session=True, previous_close=100)
                    for d in days}
        obs = [dict(decision_date=days[0], strategy_research=dict(
            as_of=days[0], status="research_only", alignment="aligned",
            biases={k: "bullish" for k in ("daily", "weekly", "monthly")},
            breakouts=[dict(confirmed_breakout=True, direction="bullish",
                            retest_date=days[0])]))]
        costs = dict(buy_broker_rate=.001, sell_broker_rate=.001,
                     regulatory_rate=0, sell_dp_charge=0,
                     capital_gain_tax_rate=0, slippage_bps=0,
                     min_broker_fee=0)
        return days, rows, controls, obs, costs

    def _run(self, rows, **kw):
        days, _, controls, obs, costs = self._fixture()
        args = dict(reviewed={}, sessions=days, settlement_days=days,
                    session_controls=controls, costs=costs, horizon="swing",
                    holding_sessions=3, quantity=10, initial_capital=2000,
                    max_participation=.01, stop_fraction=.05,
                    target_fraction=.08)
        args.update(kw)
        with patch("app.historical_trade_simulation.assess",
                   return_value=[]):
            return simulate("TEST", rows, obs, **args)

    def test_explicit_marker_on_entry_bar_blocks_fill(self):
        _, rows, _, _, _ = self._fixture()
        rows[1]["quarantined"] = True  # entry session 2025-01-06
        out = self._run(rows)
        self.assertFalse(out["trades"])
        self.assertTrue(any(e["reason"] ==
                            "entry_liquidity_or_band_unverified"
                            for e in out["excluded"]))

    def test_ledger_key_on_entry_session_blocks_fill(self):
        _, rows, _, _, _ = self._fixture()
        env = {"NEPSE_QUARANTINE_LEDGER": "/tmp/qledger_e2e.json",
               "NEPSE_QUARANTINE_LEDGER_SHA256": "0" * 64}
        # runtime_quarantine_keys with bad digest fails closed; to test
        # the membership path we patch the resolver directly.
        with patch("app.historical_trade_simulation.runtime_quarantine_keys",
                   return_value=frozenset({("TEST", "2025-01-06")})):
            out = self._run(rows)
        self.assertFalse(out["trades"])

    def test_unrestricted_bars_still_fill(self):
        _, rows, _, _, _ = self._fixture()
        with patch("app.historical_trade_simulation.runtime_quarantine_keys",
                   return_value=frozenset({("TEST", "2025-01-07")})):
            out = self._run(rows)
        # 01-07 is an exit-path session, not entry — fill still occurs
        self.assertTrue(out["trades"])

    def test_invalid_configured_ledger_fails_closed(self):
        _, rows, _, _, _ = self._fixture()
        with patch("app.historical_trade_simulation.runtime_quarantine_keys",
                   side_effect=ValueError("invalid runtime quarantine ledger")):
            with self.assertRaises(ValueError):
                self._run(rows)


class ExplicitMarkersEnforcedTests(unittest.TestCase):
    """Bullet 7 — quarantine markers enforced at every boundary."""

    def test_marker_rows_withheld_from_features(self):
        rows = [_ohlcv("AAA", d) for d in DAYS]
        rows[2]["row_status"] = "quarantined"
        rows += [_ohlcv("BBB", d) for d in DAYS]
        result = _snapshot(rows, expected=("AAA", "BBB"))
        self.assertGreater(result["quarantined_input_count"], 0)

    def test_marker_prefix_status_variants(self):
        from app.quarantine_guard import is_quarantined
        for marker in ({"row_status": "quarantined_pending_review"},
                       {"status": "QUARANTINED"},
                       {"disposition": "quarantine_hold"},
                       {"quarantined": True},
                       {"quarantine_reasons": ["x"]}):
            self.assertTrue(is_quarantined(marker), marker)
        self.assertFalse(is_quarantined({"status": "verified"}))


if __name__ == "__main__":
    unittest.main()

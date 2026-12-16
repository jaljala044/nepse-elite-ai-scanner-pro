"""T05 — actual synthetic release integration.

Executes the real consumer chain end-to-end:

  synthetic canonical bundle -> certified-history consumer ->
  scanner signal -> execution simulation (replay_strategy_horizon) ->
  portfolio ledger -> performance analytics -> dashboard payload ->
  API endpoint.

All data synthetic; labels RESEARCH_ONLY/HISTORICAL_RESEARCH; no
production promotion. Expected values computed independently.
"""
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_canonical_history_consumer import (  # noqa: E402
    build_bundle, TEST_KEY, TEST_KEY_ID, _write_keyring, OHLCV, LEDGER,
    LEDGER_HEADER, _ledger_row)
from app.canonical_history_consumer import CERT_DIMENSIONS  # noqa: E402
from app import canonical_history_consumer as chc  # noqa: E402
from app import scanner_backtest as sbt  # noqa: E402
from app import backtesting_engine as be  # noqa: E402
from app import performance_analytics as pa  # noqa: E402
from app import backtest_dashboard_export as bde  # noqa: E402

CUTOFF = "2026-03-01T00:00:00+00:00"


def _bars_from_loaded(out):
    by_sym = {}
    for b in out["bars"]:
        by_sym.setdefault(b["symbol"], []).append({
            "date": b["date"], "open": b["open"],
            "high": b["high"], "low": b["low"],
            "close": b["close"], "volume": b["volume"],
            "evidence_status": "verified",
            "source_id": b["source_id"], "evidence_id": b["evidence_id"],
            "available_at": b["available_at"]})
    for v in by_sym.values():
        v.sort(key=lambda x: x["date"])
    return by_sym


def _signal(day, horizon="swing", stop="90", target="130"):
    return {"strategy_id": "trend_momentum", "horizon": horizon,
            "symbol": "AAA", "decision_date": day,
            "decision_time": day + "T15:00:00+05:45",
            "sample_partition": "out_of_sample", "signal_id": "SIG-E2E",
            "stop": {"price": stop, "evidence_status": "verified",
                     "source_id": "LEVEL", "evidence_id": "STP-E2E",
                     "available_at": day + "T14:00:00+05:45"},
            "target": {"price": target, "evidence_status": "verified",
                       "source_id": "LEVEL", "evidence_id": "TGT-E2E",
                       "available_at": day + "T14:00:00+05:45"}}


class TestSyntheticReleasePipeline(unittest.TestCase):
    """One continuously bound generation through every consumer."""

    def setUp(self):
        trust_env=patch.dict(os.environ,{})
        trust_env.start()
        self.addCleanup(trust_env.stop)
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.repo = base / "repo"
        self.ext = base / "keys"
        _write_keyring(self.ext)
        self.kr = self.ext / "operator_keyring.json"

    def tearDown(self):
        self.tmp.cleanup()

    def _run_pipeline(self):
        # 1. synthetic certified bundle (AAA eligible rows only)
        ohlcv = OHLCV + (
            "AAA,1,2026-01-07,109,115,108,114,1300,"
            "2026-01-07T18:00:00+05:45\n"
            "AAA,1,2026-01-08,114,131,113,128,1500,"
            "2026-01-08T18:00:00+05:45\n"
            "AAA,1,2026-01-09,128,132,127,131,1400,"
            "2026-01-09T18:00:00+05:45\n"
            "AAA,1,2026-01-12,131,133,130,132,1100,"
            "2026-01-12T18:00:00+05:45\n")
        ledger = (LEDGER_HEADER +
                  _ledger_row("AAA", "1", "2026-01-05") +
                  _ledger_row("AAA", "1", "2026-01-06") +
                  _ledger_row("AAA", "1", "2026-01-07") +
                  _ledger_row("AAA", "1", "2026-01-08") +
                  _ledger_row("AAA", "1", "2026-01-09") +
                  _ledger_row("AAA", "1", "2026-01-12") +
                  _ledger_row("BBB", "2", "2026-01-05",
                              eligible="BLOCKED",
                              dims={k: "UNVERIFIED"
                                    for k in CERT_DIMENSIONS}))
        bp = build_bundle(self.repo, ohlcv=ohlcv, ledger=ledger,
                          eligible=6)
        # 2. certified-history consumer
        out = chc.load_certified_ohlcv_bars(
            bp, self.repo, keyring_path=self.kr,
            symbols={"AAA"}, decision_cutoff=CUTOFF)
        self.assertEqual(out["status"], "LOADED", out.get("reasons"))
        self.assertEqual(out["bar_count"], 6)
        self.assertEqual(out["result_label"], "HISTORICAL_RESEARCH")
        bars_by = _bars_from_loaded(out)
        bars = bars_by["AAA"]
        # 3. scanner signal -> execution simulation
        rep = sbt.replay_strategy_horizon(
            strategy_id="trend_momentum", horizon="swing",
            signals=[_signal("2026-01-05")],
            bars_by_symbol={"AAA": bars}, partition="out_of_sample",
            round_trip_cost_pct="0.4", round_trip_slippage_pct="0.2",
            sellable_after_sessions=2)
        self.assertEqual(rep["metrics"]["sample_size"], 1)
        trade = rep["trades"][0]
        self.assertEqual(trade["exit_reason"], "target")
        # independent: entry=01-06 open 104, exit=01-08 target 130
        self.assertEqual(trade["entry_price"], "104")
        self.assertEqual(trade["exit_price"], "130")
        # 4. portfolio ledger from simulated orders
        sessions = [b["date"] for b in bars]
        marks = {b["date"]: {"AAA": b["close"]} for b in bars}
        orders = [
            {"order_id": "E2E-B", "symbol": "AAA", "side": "BUY",
             "quantity": 100, "price": trade["entry_price"],
             "trade_date": trade["entry_date"], "fee": "0"},
            {"order_id": "E2E-S", "symbol": "AAA", "side": "SELL",
             "quantity": 100, "price": trade["exit_price"],
             "trade_date": trade["exit_date"], "fee": "0"},
        ]
        led = be.portfolio_ledger(
            initial_capital="100000", orders=orders,
            session_dates=sessions, settlement_sessions=2,
            mark_prices=marks)
        # independent equity: 100000 - 10400 + 13000 = 102600
        self.assertEqual(led["final_equity"], "102600")
        # 5. performance analytics
        metrics = pa.evaluate_trades(
            [{"symbol": "AAA", "side": "BUY",
              "net_return_pct": trade["net_return_pct"],
              "gross_return_pct": trade["gross_return_pct"],
              "exit_reason": trade["exit_reason"],
              "horizon": "swing", "strategy_id": "trend_momentum",
              "sector": "BANK", "entry_date": trade["entry_date"],
              "exit_date": trade["exit_date"]}],
            equity_curve=[float(o["equity"]) for o in led["equity_curve"]],
            minimum_sample=1)
        # independent: one win -> win rate 100, PF None (no losses)
        self.assertAlmostEqual(float(metrics["win_rate_pct"]), 100.0)
        # 6. dashboard payload
        payload = bde.build_dashboard_payload(
            ledger=led,
            trades=[{"symbol": "AAA", "side": "BUY",
                     "net_return_pct": trade["net_return_pct"],
                     "gross_return_pct": trade["gross_return_pct"],
                     "exit_reason": trade["exit_reason"],
                     "horizon": "swing",
                     "strategy_id": "trend_momentum",
                     "sector": "BANK"}],
            result_label="HISTORICAL_RESEARCH",
            benchmark_label="synthetic_e2e")
        self.assertEqual(payload["result_label"], "HISTORICAL_RESEARCH")
        self.assertFalse(payload["production_recommendations"])
        self.assertEqual(payload["completed_trades"], 1)
        self.assertAlmostEqual(float(payload["win_rate_pct"]), 100.0)
        self.assertIn("swing", payload["by_horizon"])
        # 7. API endpoint readback
        from fastapi.testclient import TestClient
        from app.main import app
        body = {"ledger": led,
                "trades": [{"symbol": "AAA", "side": "BUY",
                            "net_return_pct": trade["net_return_pct"],
                            "gross_return_pct":
                                trade["gross_return_pct"],
                            "exit_reason": trade["exit_reason"],
                            "horizon": "swing",
                            "strategy_id": "trend_momentum",
                            "sector": "BANK"}],
                "result_label": "HISTORICAL_RESEARCH",
                "benchmark_label": "synthetic_e2e"}
        r = TestClient(app).post("/v1/research/backtest-dashboard",
                                 json=body)
        self.assertEqual(r.status_code, 200)
        api = r.json()
        self.assertEqual(api["result_sha256"], payload["result_sha256"])
        self.assertFalse(api["production_recommendations"])
        return {"consumer": out, "replay": rep, "ledger": led,
                "metrics": metrics, "payload": payload, "api": api,
                "bundle": bp}

    def test_end_to_end_synthetic_pipeline(self):
        res = self._run_pipeline()
        # settlement measures present and reconciled
        led = res["ledger"]
        self.assertEqual(led["reconciliation_residual"], "0")
        for k in ("settled_cash", "available_trading_cash",
                  "unsettled_proceeds", "last_valuation", "final_equity"):
            self.assertIn(k, led)
        # coverage/confidence restrictions surfaced
        self.assertIn("confidence_restrictions", res["payload"])
        self.assertTrue(res["payload"]["confidence_restrictions"]
                        ["insufficient_sample"])

    def test_revoked_approval_blocks_pipeline(self):
        # same bundle but approval revoked -> consumer BLOCKED ->
        # nothing downstream can run
        ohlcv = OHLCV
        ledger = (LEDGER_HEADER +
                  _ledger_row("AAA", "1", "2026-01-05") +
                  _ledger_row("AAA", "1", "2026-01-06"))
        bp = build_bundle(self.repo, ohlcv=ohlcv, ledger=ledger,
                          eligible=2,
                          approval_over={"revoked": True})
        out = chc.load_certified_ohlcv_bars(
            bp, self.repo, keyring_path=self.kr,
            decision_cutoff=CUTOFF)
        self.assertEqual(out["status"], "BLOCKED")
        self.assertTrue(any("revoked" in r for r in out["reasons"]))
        self.assertEqual(out["bars"], [])


if __name__ == "__main__":
    unittest.main()

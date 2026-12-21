"""Formal regression tests for backtest_dashboard_export (T01).

All expectations are computed INDEPENDENTLY of the function under
test — fixtures are hand-built ledger/trade dicts and expected values
are asserted literally.
"""
import copy
import json
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import backtest_dashboard_export as bde  # noqa: E402
from app import backtesting_engine as be  # noqa: E402

SESSIONS = ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08",
            "2026-01-09", "2026-01-12", "2026-01-13", "2026-01-14",
            "2026-01-15", "2026-01-16"]


def _order(oid, side, qty, px, td, symbol="AAA", fee="0"):
    return {"order_id": oid, "symbol": symbol, "side": side,
            "quantity": qty, "price": px, "trade_date": td,
            "fee": fee}


def _ledger(orders, capital="100000", marks=None, **kw):
    return be.portfolio_ledger(
        initial_capital=capital, orders=orders,
        session_dates=kw.pop("session_dates", SESSIONS),
        settlement_sessions=kw.pop("settlement_sessions", 2),
        mark_prices=marks if marks is not None else
        {d: {"AAA": "550", "BBB": "100"} for d in SESSIONS},
        **kw)


def _trade(**kw):
    t = {"symbol": "AAA", "side": "BUY", "entry_date": "2026-01-06",
         "exit_date": "2026-01-09", "exit_reason": "target",
         "net_return_pct": "10", "gross_return_pct": "12",
         "horizon": "t_plus_2", "strategy_id": "wyckoff",
         "sector": "BANK", "regime": "bull"}
    t.update(kw)
    return t


class TestDashboardContract(unittest.TestCase):
    def test_empty_backtest(self):
        led = _ledger([], marks={})
        p = bde.build_dashboard_payload(ledger=led, trades=[])
        self.assertEqual(p["result_label"], "RESEARCH_ONLY")
        self.assertEqual(p["completed_trades"], 0)
        self.assertEqual(p["unresolved_trades"], 0)
        self.assertEqual(p["data_coverage"]["trades"], 0)
        self.assertFalse(p["production_recommendations"])
        self.assertTrue(p["result_sha256"])

    def test_single_completed_trade(self):
        led = _ledger([_order("o1", "BUY", 10, "100", "2026-01-05")],
                      marks={"2026-01-16": {"AAA": "110"}})
        p = bde.build_dashboard_payload(
            ledger=led, trades=[_trade()], result_label="RESEARCH_ONLY")
        self.assertEqual(p["completed_trades"], 1)
        self.assertEqual(p["unresolved_trades"], 0)
        # independent: one trade +10% -> win rate 100, PF infinite->None
        self.assertAlmostEqual(p["win_rate_pct"], 100.0, places=6)
        self.assertEqual(p["trade_ledger"][0]["outcome_status"],
                         "completed")
        self.assertEqual(p["trade_ledger"][0]["net_return_pct"], "10")
        self.assertEqual(p["trade_ledger"][0]["gross_return_pct"], "12")

    def test_mixed_win_loss_expectancy(self):
        trades = [_trade(net_return_pct="10", gross_return_pct="12"),
                  _trade(symbol="BBB", side="SELL",
                         net_return_pct="-5", gross_return_pct="-3",
                         exit_reason="stop", sector="INSURANCE"),
                  _trade(symbol="CCC", net_return_pct=None,
                         gross_return_pct=None, exit_reason=None,
                         horizon="positional")]
        led = _ledger([], marks={})
        p = bde.build_dashboard_payload(ledger=led, trades=trades)
        # independent math: valid n=2, wins=1 -> 50%, expectancy
        # (0.10 + -0.05)/2 = 0.025 -> 2.5%, PF = 0.10/0.05 = 2
        self.assertEqual(p["completed_trades"], 2)
        self.assertEqual(p["unresolved_trades"], 1)
        self.assertAlmostEqual(p["win_rate_pct"], 50.0, places=6)
        self.assertAlmostEqual(p["expectancy_pct"], 2.5, places=6)
        self.assertAlmostEqual(p["profit_factor"], 2.0, places=6)
        self.assertEqual(p["trade_ledger"][2]["outcome_status"],
                         "unresolved")

    def test_censored_finite_return_is_excluded_from_metrics_and_groups(self):
        trades = [
            _trade(net_return_pct="10", exit_reason="target"),
            _trade(symbol="BBB", net_return_pct="-10",
                   exit_reason="censored", sector="INSURANCE"),
        ]
        p = bde.build_dashboard_payload(ledger=_ledger([], marks={}),
                                        trades=trades)
        self.assertEqual(p["completed_trades"], 1)
        self.assertEqual(p["unresolved_trades"], 1)
        self.assertAlmostEqual(p["win_rate_pct"], 100.0, places=6)
        self.assertAlmostEqual(p["expectancy_pct"], 10.0, places=6)
        self.assertNotIn("INSURANCE", p["by_sector"])
        self.assertEqual(p["trade_ledger"][1]["outcome_status"], "unresolved")

    def test_unsettled_proceeds_visible(self):
        orders = [_order("u1", "BUY", 100, "500", "2026-01-05"),
                  _order("u2", "SELL", 50, "550", "2026-01-16")]  # last sess
        led = _ledger(orders, marks={"2026-01-16": {"AAA": "550"}})
        # sell on last session cannot settle within calendar -> rejected?
        # 01-16 idx9 +2 = idx11 >= len(10) -> settlement_beyond_calendar
        sell_ev = [e for e in led["events"] if e["order_id"] == "u2"][0]
        self.assertEqual(sell_ev["status"], "rejected")
        p = bde.build_dashboard_payload(ledger=led, trades=[])
        self.assertIn("settled_cash", led)
        self.assertIn("unsettled_proceeds", led)
        self.assertIn("last_valuation", led)
        self.assertIn("final_equity", led)

    def test_open_position_marked_unvalued(self):
        led = _ledger([_order("m1", "BUY", 10, "100", "2026-01-05")],
                      marks={})  # no marks -> unmarked positions
        p = bde.build_dashboard_payload(ledger=led, trades=[])
        self.assertIn("AAA", led["final_unmarked_positions"])
        self.assertFalse(led["final_mark_certified"])
        # dashboard must not present certified equity silently
        self.assertEqual(p["data_coverage"]["equity_completeness"],
                         "complete")  # numeric observations exist
        self.assertEqual(p["data_coverage"]["valuation_completeness"],
                         "incomplete")
        self.assertEqual(p["data_coverage"]["unmarked_positions"], ["AAA"])

    def test_breakdown_groups(self):
        trades = [
            _trade(horizon="t_plus_2", strategy_id="wyckoff",
                   sector="BANK", regime="bull",
                   net_return_pct="10", gross_return_pct="12"),
            _trade(symbol="BBB", horizon="swing",
                   strategy_id="minervini", sector="INSURANCE",
                   regime="markdown", net_return_pct="-4",
                   gross_return_pct="-2", exit_reason="stop"),
            _trade(symbol="CCC", horizon="t_plus_2",
                   strategy_id="wyckoff", sector="BANK",
                   regime="bull", net_return_pct="6",
                   gross_return_pct="8"),
        ]
        p = bde.build_dashboard_payload(ledger=_ledger([], marks={}),
                                        trades=trades)
        self.assertEqual(set(p["by_horizon"]), {"t_plus_2", "swing"})
        self.assertEqual(set(p["by_strategy"]),
                         {"wyckoff", "minervini"})
        self.assertEqual(set(p["by_sector"]), {"BANK", "INSURANCE"})
        self.assertEqual(set(p["by_regime"]), {"bull", "markdown"})
        # wyckoff group: two +10/+6 wins -> win rate 100
        self.assertAlmostEqual(
            p["by_strategy"]["wyckoff"]["win_rate_pct"], 100.0,
            places=6)

    def test_missing_classification_fields_grouped_unknown(self):
        t = _trade()
        del t["horizon"], t["strategy_id"], t["sector"], t["regime"]
        p = bde.build_dashboard_payload(ledger=_ledger([], marks={}),
                                        trades=[t])
        self.assertIn("unknown", p["by_horizon"])
        self.assertIn("unknown", p["by_strategy"])
        self.assertIn("unknown", p["by_sector"])
        self.assertIn("unknown", p["by_regime"])

    def test_nonfinite_values_json_safe(self):
        trades = [_trade(net_return_pct="nan", gross_return_pct="inf"),
                  _trade(symbol="BBB", net_return_pct="5",
                         gross_return_pct="7")]
        p = bde.build_dashboard_payload(ledger=_ledger([], marks={}),
                                        trades=trades)
        json.dumps(p)  # must not raise
        # nan/inf returns excluded -> only BBB valid -> win rate 100
        self.assertAlmostEqual(p["win_rate_pct"], 100.0, places=6)

    def test_invalid_trade_dates_do_not_crash(self):
        trades = [_trade(entry_date="not-a-date", exit_date=None,
                         exit_reason=None)]
        p = bde.build_dashboard_payload(ledger=_ledger([], marks={}),
                                        trades=trades)
        self.assertEqual(p["unresolved_trades"], 1)

    def test_tampered_digest_detectable(self):
        p1 = bde.build_dashboard_payload(
            ledger=_ledger([], marks={}), trades=[_trade()])
        p2 = bde.build_dashboard_payload(
            ledger=_ledger([], marks={}),
            trades=[_trade(net_return_pct="20")])
        self.assertNotEqual(p1["result_sha256"], p2["result_sha256"])
        # recompute independently over payload minus hash
        body = {k: v for k, v in p1.items() if k != "result_sha256"}
        import hashlib
        expect = hashlib.sha256(json.dumps(
            body, sort_keys=True, default=str).encode()).hexdigest()
        self.assertEqual(p1["result_sha256"], expect)

    def test_equity_drawdown_consistency(self):
        # independent drawdown: equity 100->120->90 -> peak120, dd 25%
        led = {"equity_curve": [
            {"date": "d1", "equity": "100000"},
            {"date": "d2", "equity": "120000"},
            {"date": "d3", "equity": "90000"},
            {"date": "d4", "equity": "110000"}]}
        p = bde.build_dashboard_payload(ledger=led, trades=[])
        dds = [x["drawdown_pct"] for x in p["drawdown_series"]]
        self.assertAlmostEqual(dds[2], 25.0, places=6)
        self.assertAlmostEqual(dds[3], (120000 - 110000) / 120000
                               * 100, places=6)
        self.assertEqual(p["max_drawdown_pct"], 25.0)

    def test_research_only_and_no_production(self):
        for label in ("RESEARCH_ONLY", "BACKTEST_BLOCKED_DATA",
                      "SYNTHETIC_TEST_PASS"):
            p = bde.build_dashboard_payload(
                ledger=_ledger([], marks={}), trades=[_trade()],
                result_label=label)
            self.assertEqual(p["result_label"], label)
            self.assertFalse(p["production_recommendations"])
            self.assertIn("not production", 
                          p["confidence_restrictions"]["note"])

    def test_confidence_restrictions_present(self):
        p = bde.build_dashboard_payload(
            ledger=_ledger([], marks={}), trades=[_trade()])
        cr = p["confidence_restrictions"]
        self.assertIn("insufficient_sample", cr)
        self.assertIn("minimum_sample", cr)
        self.assertTrue(cr["note"])

    def test_duplicate_order_ids_do_not_double_count(self):
        orders = [_order("dup", "BUY", 10, "100", "2026-01-05"),
                  _order("dup", "BUY", 10, "100", "2026-01-06")]
        led = _ledger(orders)
        self.assertEqual(led["positions"]["AAA"]["qty"], 10)
        p = bde.build_dashboard_payload(ledger=led, trades=[])
        self.assertEqual(p["data_coverage"]["equity_observations"],
                         len(led["equity_curve"]))


if __name__ == "__main__":
    unittest.main()


class TestBacktestDashboardAPI(unittest.TestCase):
    """T03 — actual API endpoint contract for the dashboard payload."""

    def _client(self):
        from fastapi.testclient import TestClient
        from app.main import app
        return TestClient(app)

    def _body(self):
        led = _ledger([_order("o1", "BUY", 10, "100",
                              "2026-01-05")],
                      marks={"2026-01-16": {"AAA": "110"}})
        return {"ledger": led, "trades": [_trade()],
                "result_label": "RESEARCH_ONLY"}

    def test_endpoint_returns_labelled_payload(self):
        r = self._client().post("/v1/research/backtest-dashboard",
                                json=self._body())
        self.assertEqual(r.status_code, 200)
        p = r.json()
        self.assertEqual(p["result_label"], "RESEARCH_ONLY")
        self.assertFalse(p["production_recommendations"])
        self.assertEqual(p["completed_trades"], 1)
        self.assertTrue(p["result_sha256"])

    def test_endpoint_rejects_bad_label(self):
        body = self._body()
        body["result_label"] = "PRODUCTION_APPROVED"
        r = self._client().post("/v1/research/backtest-dashboard",
                                json=body)
        self.assertEqual(r.status_code, 422)

    def test_endpoint_empty_backtest(self):
        led = _ledger([], marks={})
        r = self._client().post(
            "/v1/research/backtest-dashboard",
            json={"ledger": led, "trades": []})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["completed_trades"], 0)


class TestRegimeClassification(unittest.TestCase):
    """ISA-BT025 — only supported regimes; missing -> unknown."""

    def test_supported_regimes_pass(self):
        for reg in ("bull", "accumulation", "markup", "sideways",
                    "distribution", "markdown", "correction"):
            p = bde.build_dashboard_payload(
                ledger=_ledger([], marks={}),
                trades=[_trade(regime=reg)])
            self.assertIn(reg, p["by_regime"])

    def test_unsupported_and_missing_become_unknown(self):
        p = bde.build_dashboard_payload(
            ledger=_ledger([], marks={}),
            trades=[_trade(regime="bear"),
                    _trade(symbol="BBB", regime="crash",
                           exit_reason="stop")])
        t2 = dict(_trade(symbol="CCC"))
        del t2["regime"]
        p = bde.build_dashboard_payload(
            ledger=_ledger([], marks={}),
            trades=[_trade(regime="bear"), t2])
        self.assertIn("unknown", p["by_regime"])
        self.assertNotIn("bear", p["by_regime"])

    def test_market_regime_of_overrides(self):
        p = bde.build_dashboard_payload(
            ledger=_ledger([], marks={}),
            trades=[_trade(regime="bull")],
            market_regime_of={"AAA": "distribution"})
        self.assertIn("distribution", p["by_regime"])
        self.assertNotIn("bull", p["by_regime"])

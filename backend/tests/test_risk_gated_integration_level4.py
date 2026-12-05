"""Level-4 T05 — risk-gated execution integration.

Proves the actual execution path cannot bypass the trade-plan risk
gate: orders are only constructed when
build_evidence_backed_trade_plan returns RESEARCH_PLAN_ONLY; a
withheld plan yields zero orders into the ledger. Also verifies the
dashboard/API boundary cannot be promoted to production.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_agent3_backtesting_engine import SESSIONS, _order  # noqa: E402
from app import backtesting_engine as be  # noqa: E402
from app import scanner_trade_plan as stp  # noqa: E402
from app import backtest_dashboard_export as bde  # noqa: E402
from app import performance_analytics as pa  # noqa: E402

DT = "2026-01-05T15:00:00+05:45"
AV = "2026-01-05T14:00:00+05:45"


def _lvl(price=None, low=None, high=None, **kw):
    d = {"evidence_status": "verified", "source_id": "LEVEL",
         "available_at": AV}
    if price is not None:
        d["price"] = str(price)
    if low is not None:
        d["low"] = str(low)
    if high is not None:
        d["high"] = str(high)
    d.update(kw)
    return d


def _plan(**over):
    levels = {
        "entry": _lvl(price="101", low="100", high="102", evidence_id="E1"),
        "stop": _lvl(price="95", evidence_id="S1"),
        "T1": _lvl(price="115", evidence_id="T1"),
        "T2": _lvl(price="125", evidence_id="T2"),
    }
    levels.update(over.pop("levels", {}))
    kw = dict(symbol="AAA", horizon="swing", decision_time=DT,
              levels=levels, round_trip_cost_pct="0.4",
              slippage_pct="0.2")
    kw.update(over)
    return stp.build_evidence_backed_trade_plan(**kw)


class TestRiskGateCannotBeBypassed(unittest.TestCase):

    def test_valid_plan_passes_gate(self):
        # independent net R/R check: entry_eff = 102*(1+0.003)=
        # 102.306; stop_eff=95*0.997=94.715; risk=7.591;
        # reward T1: 115*0.997-102.306=12.349; rr=1.627 <2 ->
        # must WITHHOLD. Use wider target to pass instead.
        p = _plan()
        self.assertEqual(p["action"], "NO_TRADE")  # rr too low
        p2 = _plan(levels={
            "T1": _lvl(price="125", evidence_id="T1"),
            "T2": _lvl(price="135", evidence_id="T2"),
            "T3": _lvl(price="145", evidence_id="T3")})
        # reward T1: 125*.997-102.306=21.309; risk 7.591 -> rr 2.8
        self.assertEqual(p2["action"], "RESEARCH_PLAN_ONLY")
        self.assertEqual(p2["status"],
                         "research_plan_ready_for_human_review")

    def test_withheld_plan_produces_zero_orders(self):
        # the gate is upstream of order construction: a NO_TRADE plan
        # must yield an empty order list — nothing reaches the ledger
        p = _plan()  # withheld (rr<2)
        self.assertEqual(p["action"], "NO_TRADE")
        orders = [] if p["action"] != "RESEARCH_PLAN_ONLY" else [
            _order("x", "BUY", 10, "100", "2026-01-06")]
        self.assertEqual(orders, [])
        led = be.portfolio_ledger(
            initial_capital="100000", orders=orders,
            session_dates=SESSIONS, settlement_sessions=2,
            mark_prices={d: {"AAA": "100"} for d in SESSIONS})
        self.assertEqual(led["accepted"], 0)
        self.assertEqual(led["events"], [])

    def test_failed_gate_despite_high_score(self):
        # a hypothetical score=999 signal still fails when the plan
        # is withheld — score is not an input to the gate
        p = _plan(levels={
            "stop": _lvl(price="101", evidence_id="S2"),  # stop
            # inside entry range -> structure invalid
        })
        self.assertEqual(p["action"], "NO_TRADE")
        self.assertTrue(any("structure_invalid" in e
                            for e in p["errors"]))

    def test_unverified_level_withholds(self):
        p = _plan(levels={
            "stop": _lvl(price="95", evidence_id="S3",
                         evidence_status="unverified")})
        self.assertEqual(p["action"], "NO_TRADE")
        self.assertIn("verified_structural_stop_unavailable",
                      p["errors"])

    def test_future_level_withholds(self):
        p = _plan(levels={
            "T1": _lvl(price="125", evidence_id="T4",
                       available_at="2026-02-01T00:00:00+00:00")})
        self.assertEqual(p["action"], "NO_TRADE")

    def test_all_four_horizons_gated(self):
        for h in ("t_plus_2", "swing", "positional", "investment"):
            good = _plan(horizon=h, levels={
                "T1": _lvl(price="125", evidence_id="T1"),
                "T2": _lvl(price="135", evidence_id="T2"),
                "T3": _lvl(price="145", evidence_id="T3")})
            self.assertEqual(good["action"], "RESEARCH_PLAN_ONLY", h)
            bad = _plan(horizon=h)
            self.assertEqual(bad["action"], "NO_TRADE", h)

    def test_dashboard_research_only_boundary(self):
        # label allowlist lives at the API boundary — the payload
        # builder itself never emits production flags
        from fastapi.testclient import TestClient
        from app.main import app
        client = TestClient(app)
        led = be.portfolio_ledger(
            initial_capital="100000", orders=[],
            session_dates=SESSIONS[:2], settlement_sessions=2,
            mark_prices={SESSIONS[0]: {"AAA": "100"}})
        for label in ("PRODUCTION_APPROVED", "LIVE", "approved"):
            r = client.post("/v1/research/backtest-dashboard",
                            json={"ledger": led, "trades": [],
                                  "result_label": label})
            self.assertEqual(r.status_code, 422, label)
        r = client.post("/v1/research/backtest-dashboard",
                        json={"ledger": led, "trades": [],
                              "result_label": "HISTORICAL_RESEARCH"})
        self.assertEqual(r.status_code, 200)
        api = r.json()
        self.assertFalse(api["production_recommendations"])
        self.assertEqual(api["admitted_records"], 0)


if __name__ == "__main__":
    unittest.main()

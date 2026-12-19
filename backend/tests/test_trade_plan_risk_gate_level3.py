"""Level-3 T02 — mandatory trade-plan risk gate acceptance.

Verifies the evidence-backed trade plan + risk-limited sizing gates
across all four horizons, with independently computed reward/risk.
A high numerical score can never bypass a failed gate — the plan
consumes only verified level evidence, never scores.
"""
import sys
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.scanner_trade_plan import build_evidence_backed_trade_plan
from app.scanner_risk_engine import calculate_risk_limited_position

CUTOFF = "2026-12-01T12:00:00+05:45"
AVAILABLE = "2026-12-01T11:00:00+05:45"
HORIZONS = ("t_plus_2", "swing", "positional", "investment")


def level(price, **extra):
    return {"price": str(price), "evidence_status": "verified",
            "source_id": "SRC", "evidence_id": "EV-" + str(price),
            "available_at": AVAILABLE, **extra}


def levels(entry=(100, 102), stop=95, t1=120, t2=130, t3=145):
    return {"entry": {"low": str(entry[0]), "high": str(entry[1]),
                      **level(entry[0])},
            "stop": level(stop), "T1": level(t1), "T2": level(t2),
            "T3": level(t3)}


def net_rr(entry_high, stop, t1, cost="0.4", slip="0.2"):
    """Independent replication of the documented net-R/R formula."""
    rate = (Decimal(cost) + Decimal(slip)) / Decimal("100")
    entry_eff = Decimal(str(entry_high)) * (1 + rate / 2)
    stop_eff = Decimal(str(stop)) * (1 - rate / 2)
    risk = entry_eff - stop_eff
    reward = Decimal(str(t1)) * (1 - rate / 2) - entry_eff
    return reward / risk


class TestAllHorizonsRiskGate(unittest.TestCase):
    def test_valid_plan_all_four_horizons(self):
        for hz in HORIZONS:
            r = build_evidence_backed_trade_plan(
                symbol="T", horizon=hz, decision_time=CUTOFF,
                levels=levels(), round_trip_cost_pct="0.4",
                slippage_pct="0.2")
            self.assertEqual(r["status"],
                             "research_plan_ready_for_human_review", hz)
            self.assertEqual(r["action"], "RESEARCH_PLAN_ONLY", hz)
            self.assertFalse(r["production_enabled"], hz)

    def test_net_rr_matches_independent_calculation(self):
        r = build_evidence_backed_trade_plan(
            symbol="T", horizon="swing", decision_time=CUTOFF,
            levels=levels(), round_trip_cost_pct="0.4",
            slippage_pct="0.2")
        expected = net_rr(102, 95, 120)
        self.assertAlmostEqual(
            float(r["net_reward_risk"]["T1"]), float(expected), places=9)
        # sanity: gross RR = (120-102)/(102-95)=18/7≈2.57; net must be
        # lower than gross because costs/slippage are charged
        self.assertLess(float(r["net_reward_risk"]["T1"]), 18 / 7)
        self.assertGreaterEqual(float(r["net_reward_risk"]["T1"]), 2.0)

    def test_gross_passes_net_fails_withheld(self):
        # gross RR >= 2 but net of costs < 2 -> withheld
        # entry 100-102, stop 98 (risk ~4 gross), T1 110
        # gross=(110-102)/(102-98)=2.0; net dragged below 2 by costs
        r = build_evidence_backed_trade_plan(
            symbol="T", horizon="positional", decision_time=CUTOFF,
            levels=levels(entry=(100, 102), stop=98, t1=110, t2=None,
                          t3=None),
            round_trip_cost_pct="1.0", slippage_pct="0.5")
        # levels() puts t2/t3 anyway; craft explicitly instead
        lv = levels(entry=(100, 102), stop=98, t1=110)
        lv["T2"] = lv["T3"] = None
        # _verified_level(None) -> None -> target_order skipped
        r = build_evidence_backed_trade_plan(
            symbol="T", horizon="positional", decision_time=CUTOFF,
            levels=lv, round_trip_cost_pct="1.0",
            slippage_pct="0.5")
        self.assertEqual(r["action"], "NO_TRADE")

    def test_high_score_cannot_bypass_failed_gate(self):
        # inject score/confidence fields everywhere — plan ignores them
        lv = levels(entry=(100, 102), stop=105, t1=110)  # stop>entry bad
        for k in ("stop", "T1", "T2", "T3"):
            if lv.get(k):
                lv[k]["score"] = "1000"
                lv[k]["confidence"] = "0.99"
        lv["entry"]["score"] = "1000"
        r = build_evidence_backed_trade_plan(
            symbol="T", horizon="investment", decision_time=CUTOFF,
            levels=lv, round_trip_cost_pct="0.4",
            slippage_pct="0.2")
        self.assertEqual(r["action"], "NO_TRADE")
        self.assertIn("long_entry_stop_T1_structure_invalid", r["errors"])

    def test_low_net_rr_withheld(self):
        # target too close: gross RR < 2 clearly
        r = build_evidence_backed_trade_plan(
            symbol="T", horizon="t_plus_2", decision_time=CUTOFF,
            levels=levels(entry=(100, 102), stop=95, t1=108),
            round_trip_cost_pct="0.4", slippage_pct="0.2")
        self.assertEqual(r["action"], "NO_TRADE")
        self.assertIn("net_T1_reward_risk_below_minimum", r["errors"])

    def test_unverified_and_restricted_levels_rejected(self):
        for mutate in (
                lambda l: l["stop"].update(evidence_status="unverified"),
                lambda l: l["stop"].update(evidence_status="restricted"),
                lambda l: l["stop"].update(source_id=""),
                lambda l: l["stop"].update(evidence_id=""),
                lambda l: l["stop"].update(price="0"),
                lambda l: l["stop"].update(price="abc")):
            lv = levels()
            mutate(lv)
            r = build_evidence_backed_trade_plan(
                symbol="T", horizon="swing", decision_time=CUTOFF,
                levels=lv, round_trip_cost_pct="0.4",
                slippage_pct="0.2")
            self.assertEqual(r["action"], "NO_TRADE", mutate)
            self.assertIsNone(r["stop"])

    def test_future_level_availability_rejected(self):
        lv = levels()
        lv["T1"]["available_at"] = "2026-12-02T00:00:00+05:45"
        r = build_evidence_backed_trade_plan(
            symbol="T", horizon="swing", decision_time=CUTOFF,
            levels=lv, round_trip_cost_pct="0.4", slippage_pct="0.2")
        self.assertEqual(r["action"], "NO_TRADE")

    def test_unsupported_horizon_rejected(self):
        with self.assertRaises(ValueError):
            build_evidence_backed_trade_plan(
                symbol="T", horizon="scalp", decision_time=CUTOFF,
                levels=levels(), round_trip_cost_pct="0.4",
                slippage_pct="0.2")

    def test_naive_decision_time_rejected(self):
        with self.assertRaises(ValueError):
            build_evidence_backed_trade_plan(
                symbol="T", horizon="swing",
                decision_time="2026-12-01 12:00:00",
                levels=levels(), round_trip_cost_pct="0.4",
                slippage_pct="0.2")


class TestRiskLimitedSizing(unittest.TestCase):
    """Independent verification of the four quantity caps."""

    def params(self, **kw):
        p = dict(equity=100000, available_cash=50000, entry_price=100,
                 structural_stop=95, average_daily_volume=10000)
        p.update(kw)
        return p

    def test_caps_computed_independently(self):
        r = calculate_risk_limited_position(**self.params())
        # independent: rate=0, risk/share=100-95*(1-0.05/100)... gap
        # stress default 5% -> stressed stop 90.25; risk/share =
        # 100 - 90.25*1.0 = 9.75 (half_rate=0)
        risk_qty = int(Decimal(100000) * Decimal("1") / 100
                       / Decimal("9.75"))  # risk_pct=1% -> 1000/9.75
        # risk_budget=1000; risk_qty=floor(1000/9.75)=102
        self.assertEqual(r["quantity_caps"]["risk"], 102)
        # cash: 50000/100=500 ; allocation: 20000/100=200
        self.assertEqual(r["quantity_caps"]["cash"], 500)
        self.assertEqual(r["quantity_caps"]["allocation"], 200)
        # liquidity: 10000*5%=500
        self.assertEqual(r["quantity_caps"]["liquidity_adv"], 500)
        # min(102 risk, 500 cash, 200 alloc, 500 liq) = 102 -> risk binds
        self.assertEqual(r["quantity"], 102)
        self.assertEqual(r["limiting_constraint"], "risk")

    def test_missing_inputs_fail_closed(self):
        for field in ("equity", "available_cash", "entry_price",
                      "structural_stop", "average_daily_volume"):
            p = self.params()
            p[field] = None
            r = calculate_risk_limited_position(**p)
            self.assertEqual(r["status"], "blocked", field)
            self.assertEqual(r["quantity"], 0)

    def test_stop_not_below_entry_blocked(self):
        for bad_stop in (100, 105, 0, -5):
            r = calculate_risk_limited_position(
                **self.params(structural_stop=bad_stop))
            self.assertEqual(r["status"], "blocked", bad_stop)

    def test_risk_cap_cannot_be_raised(self):
        # risk_pct above hard 2% cap -> blocked even if requested
        r = calculate_risk_limited_position(
            **self.params(risk_pct=Decimal("2.5")))
        self.assertEqual(r["status"], "blocked")

    def test_gap_stress_monotone_reduces_size(self):
        q0 = calculate_risk_limited_position(
            **self.params(settlement_gap_stress_pct=0))
        q10 = calculate_risk_limited_position(
            **self.params(settlement_gap_stress_pct=10))
        q20 = calculate_risk_limited_position(
            **self.params(settlement_gap_stress_pct=20))
        self.assertGreaterEqual(q0["quantity"], q10["quantity"])
        self.assertGreaterEqual(q10["quantity"], q20["quantity"])

    def test_unsettled_cash_cannot_fund(self):
        # available_cash already excludes unsettled upstream; verify
        # sizing uses ONLY the supplied available figure
        r = calculate_risk_limited_position(
            **self.params(available_cash=1000))
        self.assertLessEqual(r["quantity"],
                             r["quantity_caps"]["cash"])


if __name__ == "__main__":
    unittest.main()

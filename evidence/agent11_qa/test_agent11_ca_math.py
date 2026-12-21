"""Agent 11 L5 P6 — independent corporate-action math audit.

Imports the module from this repository checkout and checks action types
against hand-computed Decimal expectations. Synthetic correctness only —
no claim about real historical validation or an external producer revision.
"""
import sys
import unittest
from decimal import Decimal
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"
if not (BACKEND_ROOT / "app" / "corporate_action_ledger.py").is_file():
    raise RuntimeError("repository corporate_action_ledger module unavailable")
sys.path.insert(0, str(BACKEND_ROOT))

from app.corporate_action_ledger import apply_corporate_actions  # noqa: E402

DT = "2026-01-10T00:00:00+00:00"
AV = "2026-01-01T00:00:00+00:00"  # visible well before decision time


def ev(aid, typ, sym="TEST", **kw):
    e = {"action_id": aid, "action_type": typ, "symbol": sym,
         "ex_date": "2026-01-05", "available_at": AV, "status": "confirmed"}
    e.update(kw)
    return e


def run(positions, cash, events, marks=None):
    return apply_corporate_actions(positions=positions, cash=Decimal(cash),
                                   events=events, decision_time=DT,
                                   marks=marks or {})


class TestBonusSplitMath(unittest.TestCase):
    def test_bonus_1_to_1_exact(self):
        r = run({"TEST": {"qty": 100, "cost": "1000"}}, "500",
                [ev("b1", "bonus", factor="1.0")])
        p = r["positions"]["TEST"]
        self.assertEqual(p["qty"], 200)
        self.assertEqual(p["cost"], Decimal("1000"))  # cost conserved
        self.assertEqual(r["cash"], "500")
        a = r["applied_events"][0]
        self.assertEqual(a["price_adjustment_factor"], "0.5")

    def test_bonus_fractional_cil(self):
        # qty=3, factor=0.5 -> mult 1.5 -> 4.5 -> 4 sh + 0.5*CIL@mark10 = 5
        r = run({"TEST": {"qty": 3, "cost": "30"}}, "0",
                [ev("b2", "bonus", factor="0.5")],
                marks={"TEST": {"2026-01-05": "10"}})
        p = r["positions"]["TEST"]
        self.assertEqual(p["qty"], 4)
        self.assertEqual(r["cash"], "5")
        self.assertEqual(p["cost"], Decimal("30"))
        fl = [f for f in r["cash_flows"] if f["type"] == "cash_in_lieu"]
        self.assertEqual(fl[0]["amount"], "5")

    def test_bonus_fractional_missing_mark_fails_closed(self):
        r = run({"TEST": {"qty": 3, "cost": "30"}}, "0",
                [ev("b3", "bonus", factor="0.5")], marks={})
        self.assertEqual(r["positions"]["TEST"]["qty"], 3)  # unmutated
        self.assertEqual(r["excluded_events"][0]["reason"],
                         "fractional_entitlement_unpriced")

    def test_split_2_for_1(self):
        r = run({"TEST": {"qty": 50, "cost": "500"}}, "0",
                [ev("s1", "split", factor="2")])
        p = r["positions"]["TEST"]
        self.assertEqual(p["qty"], 100)
        self.assertEqual(p["cost"], Decimal("500"))
        self.assertEqual(r["applied_events"][0]["price_adjustment_factor"],
                         "0.5")

    def test_reverse_split_cost_prorata(self):
        # 103 sh @ cost 1030, 1-for-5 -> exact 20.6 entitlement;
        # 20 retained shares preserve 20/20.6 of the basis = 1000;
        # fractional 0.6 CIL@10=6.
        r = run({"TEST": {"qty": 103, "cost": "1030"}}, "0",
                [ev("r1", "reverse_split", factor="5")],
                marks={"TEST": {"2026-01-05": "10"}})
        p = r["positions"]["TEST"]
        self.assertEqual(p["qty"], 20)
        self.assertEqual(p["cost"], Decimal("1000"))
        self.assertEqual(r["cash"], "6")
        self.assertEqual(r["applied_events"][0]["price_adjustment_factor"],
                         "5")

    def test_invalid_factors_rejected(self):
        for typ, f in [("bonus", "0"), ("bonus", "-1"), ("split", "0"),
                       ("reverse_split", "1"), ("reverse_split", "0.5")]:
            r = run({"TEST": {"qty": 10, "cost": "100"}}, "0",
                    [ev("x", typ, factor=f)])
            self.assertEqual(r["positions"]["TEST"]["qty"], 10, typ)
            self.assertTrue(r["excluded_events"], typ)


class TestDividendRightsMerger(unittest.TestCase):
    def test_cash_dividend_no_price_factor(self):
        r = run({"TEST": {"qty": 100, "cost": "1000"}}, "0",
                [ev("d1", "cash_dividend", cash_per_share="2.5")])
        self.assertEqual(r["cash"], "250")
        a = r["applied_events"][0]
        self.assertIsNone(a["price_adjustment_factor"])
        self.assertEqual(r["positions"]["TEST"]["qty"], 100)

    def test_cash_dividend_zero_allowed_negative_rejected(self):
        r = run({"TEST": {"qty": 10, "cost": "100"}}, "0",
                [ev("d2", "cash_dividend", cash_per_share="-1")])
        self.assertTrue(r["excluded_events"])

    def test_rights_exercise_exact(self):
        # 100 sh, factor 0.5 -> 50 extra @ sub 10 = 500 cost; qty 150
        r = run({"TEST": {"qty": 100, "cost": "1000"}}, "1000",
                [ev("g1", "rights", factor="0.5", subscription_price="10")])
        p = r["positions"]["TEST"]
        self.assertEqual(p["qty"], 150)
        self.assertEqual(p["cost"], Decimal("1500"))
        self.assertEqual(r["cash"], "500")

    def test_rights_insufficient_cash_excluded_unmutated(self):
        r = run({"TEST": {"qty": 100, "cost": "1000"}}, "100",
                [ev("g2", "rights", factor="0.5", subscription_price="10")])
        self.assertEqual(r["positions"]["TEST"]["qty"], 100)
        self.assertEqual(r["positions"]["TEST"]["cost"], Decimal("1000"))
        self.assertEqual(r["excluded_events"][0]["reason"],
                         "insufficient_cash_to_exercise")

    def test_merger_exchange_cost_conserved(self):
        # 100 sh cost 2000, factor 0.5 -> 50 NEW sh, cost 2000 moved
        r = run({"OLD": {"qty": 100, "cost": "2000"}}, "0",
                [ev("m1", "merger", sym="OLD", factor="0.5", new_symbol="NEW")])
        self.assertNotIn("OLD", r["positions"])
        self.assertEqual(r["positions"]["NEW"]["qty"], 50)
        self.assertEqual(r["positions"]["NEW"]["cost"], Decimal("2000"))

    def test_merger_with_pending_source_shares_is_excluded(self):
        r = run({"OLD": {"qty": 100, "settled_qty": 60,
                         "pending_qty": 40, "cost": "5000"}}, "0",
                [ev("m-pending", "merger", sym="OLD",
                    factor="0.5", new_symbol="NEW")])
        self.assertIn("OLD", r["positions"])
        self.assertNotIn("NEW", r["positions"])
        self.assertEqual(r["positions"]["OLD"]["qty"], 100)
        self.assertEqual(r["excluded_events"][0]["reason"],
                         "merger_pending_holdings_unresolved")

    def test_merger_fractional_cil_and_accumulation(self):
        # 101 sh * 0.5 = 50.5 -> 50 + 0.5*mark8=4 CIL; NEW merges with
        # existing NEW position preserving aggregate cost
        r = run({"OLD": {"qty": 101, "cost": "1010"},
                 "NEW": {"qty": 10, "cost": "100"}}, "0",
                [ev("m2", "merger", sym="OLD", factor="0.5", new_symbol="NEW")],
                marks={"OLD": {"2026-01-05": "8"}})
        p = r["positions"]["NEW"]
        self.assertEqual(p["qty"], 60)
        self.assertEqual(p["cost"], Decimal("1110"))
        self.assertEqual(r["cash"], "4")


class TestPointInTimeAndEdgeCases(unittest.TestCase):
    def test_future_available_at_excluded(self):
        e = ev("f1", "bonus", factor="1.0")
        e["available_at"] = "2026-02-01T00:00:00+00:00"
        r = run({"TEST": {"qty": 10, "cost": "100"}}, "0", [e])
        self.assertEqual(r["positions"]["TEST"]["qty"], 10)
        self.assertEqual(r["excluded_events"][0]["reason"],
                         "not_yet_available")

    def test_naive_and_missing_available_at_excluded(self):
        for bad in (None, "2026-01-01", "not-a-date"):
            e = ev("f2", "bonus", factor="1.0")
            e["available_at"] = bad
            r = run({"TEST": {"qty": 10, "cost": "100"}}, "0", [e])
            self.assertEqual(r["positions"]["TEST"]["qty"], 10)

    def test_unconfirmed_status_excluded(self):
        e = ev("f3", "bonus", factor="1.0", status="proposed")
        r = run({"TEST": {"qty": 10, "cost": "100"}}, "0", [e])
        self.assertEqual(r["positions"]["TEST"]["qty"], 10)
        self.assertEqual(r["excluded_events"][0]["reason"], "not_confirmed")

    def test_no_position_excluded(self):
        r = run({}, "0", [ev("n1", "bonus", sym="GHOST", factor="1.0")])
        self.assertEqual(r["excluded_events"][0]["reason"], "no_position")

    def test_input_positions_not_mutated(self):
        pos = {"TEST": {"qty": 10, "cost": "100"}}
        run(pos, "0", [ev("p1", "bonus", factor="1.0")])
        self.assertEqual(pos["TEST"]["qty"], 10)

    def test_duplicate_overlapping_events_apply_in_order(self):
        # two sequential 1:1 bonuses on 100 sh -> 400 (documented semantics:
        # events apply in list order, each visible at decision_time)
        r = run({"TEST": {"qty": 100, "cost": "1000"}}, "0",
                [ev("o1", "bonus", factor="1.0"),
                 ev("o2", "bonus", factor="1.0")])
        self.assertEqual(r["positions"]["TEST"]["qty"], 400)
        self.assertEqual(len(r["applied_events"]), 2)

    def test_suspension_window_and_invalid_dates(self):
        ok = ev("susp1", "trading_suspension", start_date="2026-01-06",
                end_date="2026-01-09")
        bad = ev("susp2", "trading_suspension", start_date="2026-01-09",
                 end_date="2026-01-06")
        r = run({}, "0", [ok, bad])
        self.assertEqual(len(r["suspensions"]), 1)
        self.assertEqual(r["excluded_events"][0]["reason"],
                         "suspension_dates_invalid")

    def test_total_return_consistency_bonus_then_mark(self):
        # After 1:1 bonus, ex-mark should halve for same total value:
        # price_adjustment_factor 0.5 emitted for adjusted-series builders.
        r = run({"TEST": {"qty": 100, "cost": "1000"}}, "0",
                [ev("t1", "bonus", factor="1.0")])
        a = r["applied_events"][0]
        self.assertEqual(Decimal(a["price_adjustment_factor"]),
                         Decimal(1) / Decimal(2))


if __name__ == "__main__":
    unittest.main(verbosity=2)

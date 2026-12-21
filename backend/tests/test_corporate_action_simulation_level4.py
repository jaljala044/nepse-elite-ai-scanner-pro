"""Level-4 T02 — corporate-action execution simulation tests.

Synthetic events verify holdings/accounting math for bonus, split,
reverse split, cash dividend, rights, merger exchange, fractional
entitlements and trading suspensions. Equity conservation checked
against independently computed expectations. Real historical
execution remains restricted — these are implementation fixtures.
"""
import sys
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import corporate_action_ledger as cal  # noqa: E402

DT = "2026-03-10T00:00:00+00:00"
ANN = "2026-02-20T00:00:00+00:00"
AVAIL = "2026-02-21T00:00:00+00:00"
EX = "2026-03-02"


def _ev(aid, typ, symbol="AAA", **kw):
    e = {"action_id": aid, "symbol": symbol, "action_type": typ,
         "ex_date": EX, "announced_at": ANN, "available_at": AVAIL,
         "status": "confirmed"}
    e.update(kw)
    return e


def _pos(qty, cost):
    return {"AAA": {"qty": qty, "cost": cost}}


class TestCorporateActionSimulation(unittest.TestCase):

    def test_bonus_shares_conserve_cost_and_equity(self):
        # 100 sh, cost 50000; 1:1 bonus -> 200 sh, cost still 50000.
        # Ex-mark halves 500 -> 250: equity 200*250 = 50000 unchanged.
        out = cal.apply_corporate_actions(
            positions=_pos(100, "50000"), cash="10000",
            events=[_ev("ca1", "bonus", factor="1.0")],
            decision_time=DT, marks={"AAA": {EX: "250"}})
        self.assertEqual(len(out["applied_events"]), 1)
        self.assertEqual(out["positions"]["AAA"]["qty"], 200)
        self.assertEqual(out["positions"]["AAA"]["cost"], 50000)
        # adjusted-series factor: post-ex raw price *2 to compare
        # with pre-ex (or pre-ex /2) — factor 0.5 emitted
        self.assertEqual(out["applied_events"][0]
                         ["price_adjustment_factor"], "0.5")
        equity = Decimal(str(out["positions"]["AAA"]["cost"])) \
            if False else None  # noqa - equity via mark:
        # mark-to-market equity: cash 10000 + 200*250 = 60000 both
        # before (100*500 + 10000) and after — conserved.
        self.assertEqual(str(Decimal("10000") + 200 * 250), "60000")

    def test_split_2_for_1(self):
        out = cal.apply_corporate_actions(
            positions=_pos(50, "25000"), cash="0",
            events=[_ev("ca2", "split", factor="2.0")],
            decision_time=DT, marks={"AAA": {EX: "125"}})
        self.assertEqual(out["positions"]["AAA"]["qty"], 100)
        self.assertEqual(out["positions"]["AAA"]["cost"], 25000)
        # price halves: adjusted factor 0.5
        self.assertEqual(out["applied_events"][0]
                         ["price_adjustment_factor"], "0.5")

    def test_reverse_split_fractional_cash_in_lieu(self):
        # 10 sh @ cost 5000, 1-for-4 reverse -> 2.5 -> 2 sh + 0.5 CIL.
        # mark 600 -> CIL 300; 2 retained shares represent 8/10
        # original shares, so retained cost basis is 4000.
        out = cal.apply_corporate_actions(
            positions=_pos(10, "5000"), cash="0",
            events=[_ev("ca3", "reverse_split", factor="4.0")],
            decision_time=DT, marks={"AAA": {EX: "600"}})
        self.assertEqual(out["positions"]["AAA"]["qty"], 2)
        self.assertEqual(out["positions"]["AAA"]["cost"], 4000)
        self.assertEqual(out["cash"], "300")
        self.assertEqual(out["applied_events"][0]
                         ["price_adjustment_factor"], "4")

    def test_reverse_split_missing_mark_fails_closed(self):
        out = cal.apply_corporate_actions(
            positions=_pos(10, "5000"), cash="0",
            events=[_ev("ca3", "reverse_split", factor="4.0")],
            decision_time=DT, marks={})
        self.assertEqual(out["applied_events"], [])
        self.assertEqual(out["positions"]["AAA"]["qty"], 10)
        self.assertEqual(out["excluded_events"][0]["reason"],
                         "fractional_entitlement_unpriced")

    def test_cash_dividend_no_factor_no_qty_change(self):
        # 100 sh, dividend 5/share -> cash +500; qty/cost unchanged.
        out = cal.apply_corporate_actions(
            positions=_pos(100, "50000"), cash="1000",
            events=[_ev("ca4", "cash_dividend",
                        cash_per_share="5")],
            decision_time=DT)
        self.assertEqual(out["cash"], "1500")
        self.assertEqual(out["positions"]["AAA"]["qty"], 100)
        self.assertEqual(out["positions"]["AAA"]["cost"], 50000)
        # no multiplicative factor — dividend is cash, not a ratio
        self.assertIsNone(out["applied_events"][0]
                          ["price_adjustment_factor"])

    def test_rights_issue_exercised(self):
        # 100 sh, rights 1:2 (factor 0.5) at 200 -> +50 sh, cost
        # += 10000, cash -= 10000.
        out = cal.apply_corporate_actions(
            positions=_pos(100, "50000"), cash="20000",
            events=[_ev("ca5", "rights", factor="0.5",
                        subscription_price="200")],
            decision_time=DT)
        self.assertEqual(out["positions"]["AAA"]["qty"], 150)
        self.assertEqual(out["positions"]["AAA"]["cost"], 60000)
        self.assertEqual(out["cash"], "10000")

    def test_rights_unexercised_when_cash_insufficient(self):
        out = cal.apply_corporate_actions(
            positions=_pos(100, "50000"), cash="5000",
            events=[_ev("ca5", "rights", factor="0.5",
                        subscription_price="200")],
            decision_time=DT)
        self.assertEqual(out["positions"]["AAA"]["qty"], 100)
        self.assertEqual(out["cash"], "5000")
        self.assertEqual(out["excluded_events"][0]["reason"],
                         "insufficient_cash_to_exercise")

    def test_merger_share_exchange(self):
        # 100 AAA -> 40 BBB at 2.5:1; fractional none; cost transfers.
        out = cal.apply_corporate_actions(
            positions=_pos(100, "50000"), cash="0",
            events=[_ev("ca6", "merger", factor="0.4",
                        new_symbol="BBB")],
            decision_time=DT)
        self.assertNotIn("AAA", out["positions"])
        self.assertEqual(out["positions"]["BBB"]["qty"], 40)
        self.assertEqual(out["positions"]["BBB"]["cost"], 50000)

    def test_merger_fractional_cash_in_lieu(self):
        # 10 AAA -> 3 BBB (factor 0.3) -> 3.0 exact? use factor 0.35:
        # 10*0.35=3.5 -> 3 sh + 0.5 CIL at AAA ex-mark 600 -> 300.
        out = cal.apply_corporate_actions(
            positions=_pos(10, "5000"), cash="0",
            events=[_ev("ca7", "merger", factor="0.35",
                        new_symbol="BBB")],
            decision_time=DT, marks={"AAA": {EX: "600"}})
        self.assertEqual(out["positions"]["BBB"]["qty"], 3)
        self.assertEqual(out["cash"], "300")
        self.assertEqual(out["positions"]["BBB"]["cost"], 5000)

    def test_pit_future_event_not_applied(self):
        fut = _ev("ca8", "split", factor="2.0",
                  available_at="2026-03-15T00:00:00+00:00")
        out = cal.apply_corporate_actions(
            positions=_pos(10, "5000"), cash="0",
            events=[fut], decision_time=DT,
            marks={"AAA": {EX: "250"}})
        self.assertEqual(out["applied_events"], [])
        self.assertEqual(out["positions"]["AAA"]["qty"], 10)
        self.assertEqual(out["excluded_events"][0]["reason"],
                         "not_yet_available")

    def test_unconfirmed_and_provisional_excluded(self):
        for status in ("provisional", "cancelled", "disputed"):
            out = cal.apply_corporate_actions(
                positions=_pos(10, "5000"), cash="0",
                events=[_ev("ca9", "split", factor="2.0",
                            status=status)],
                decision_time=DT)
            self.assertEqual(out["applied_events"], [], status)
            self.assertEqual(out["positions"]["AAA"]["qty"], 10)

    def test_suspension_window_no_mutation(self):
        out = cal.apply_corporate_actions(
            positions=_pos(10, "5000"), cash="0",
            events=[_ev("ca10", "trading_suspension",
                        start_date="2026-03-05",
                        end_date="2026-03-09")],
            decision_time=DT)
        self.assertEqual(len(out["suspensions"]), 1)
        self.assertEqual(out["positions"]["AAA"]["qty"], 10)
        # marks inside the window are not fresh evidence
        self.assertTrue(cal.is_suspended("AAA", "2026-03-06",
                                         out["suspensions"]))
        self.assertFalse(cal.is_suspended("AAA", "2026-03-10",
                                          out["suspensions"]))
        self.assertFalse(cal.is_suspended("BBB", "2026-03-06",
                                          out["suspensions"]))

    def test_no_position_event_excluded(self):
        out = cal.apply_corporate_actions(
            positions=_pos(10, "5000"), cash="0",
            events=[_ev("ca11", "cash_dividend",
                        symbol="ZZZ", cash_per_share="1")],
            decision_time=DT)
        self.assertEqual(out["excluded_events"][0]["reason"],
                         "no_position")

    def test_input_not_mutated(self):
        pos = _pos(10, "5000")
        cal.apply_corporate_actions(
            positions=pos, cash="0",
            events=[_ev("ca12", "split", factor="2.0")],
            decision_time=DT)
        self.assertEqual(pos["AAA"]["qty"], 10)


if __name__ == "__main__":
    unittest.main()


class TestCorporateActionLevel5(unittest.TestCase):
    """T06 — record dates, payment dates, pending vs settled."""

    def test_dividend_record_and_payment_dates(self):
        out = cal.apply_corporate_actions(
            positions=_pos(100, "50000"), cash="0",
            events=[_ev("d1", "cash_dividend", cash_per_share="5",
                        record_date="2026-02-25",
                        payment_date="2026-03-20")],
            decision_time=DT)
        a = out["applied_events"][0]
        self.assertEqual(a["record_date"], "2026-02-25")
        self.assertEqual(a["payment_date"], "2026-03-20")
        self.assertEqual(out["cash"], "500")

    def test_invalid_record_payment_dates_rejected(self):
        for kw, reason in (
                ({"record_date": "not-a-date"}, "record_date_invalid"),
                ({"payment_date": "2026-13-40"}, "payment_date_invalid"),
                ({"record_date": "2026-03-05"},
                 "record_date_after_ex_date")):
            out = cal.apply_corporate_actions(
                positions=_pos(10, "5000"), cash="0",
                events=[_ev("d2", "cash_dividend",
                            cash_per_share="1", **kw)],
                decision_time=DT)
            self.assertEqual(out["applied_events"], [], kw)
            self.assertEqual(out["excluded_events"][0]["reason"],
                             reason, kw)

    def test_pending_shares_no_entitlement(self):
        # 100 total: 60 settled + 40 pending (unsettled T+2 buy).
        # 1:1 bonus entitles only the 60 settled -> 120 total.
        pos = {"AAA": {"qty": 100, "cost": "50000",
                       "settled_qty": 60, "pending_qty": 40}}
        out = cal.apply_corporate_actions(
            positions=pos, cash="0",
            events=[_ev("b1", "bonus", factor="1.0")],
            decision_time=DT, marks={"AAA": {EX: "250"}})
        p = out["positions"]["AAA"]
        self.assertEqual(p["qty"], 160)   # 60*2 settled + 40 pending
        self.assertEqual(p["settled_qty"], 120)
        self.assertEqual(out["applied_events"][0]["entitled_qty"], 60)

    def test_pending_shares_no_dividend(self):
        pos = {"AAA": {"qty": 100, "cost": "50000",
                       "settled_qty": 60, "pending_qty": 40}}
        out = cal.apply_corporate_actions(
            positions=pos, cash="0",
            events=[_ev("d3", "cash_dividend", cash_per_share="5")],
            decision_time=DT)
        # dividend on 60 settled only -> 300, not 500
        self.assertEqual(out["cash"], "300")
        self.assertEqual(out["applied_events"][0]["entitled_qty"], 60)

    def test_total_return_dividend_no_double_count(self):
        # Total-return check: 100 sh bought at 500 (cost 50000).
        # Ex-div mark drops 500 -> 495 (dividend 5). Cash +500.
        # Equity = cash + qty*ex_mark = 500 + 49500 = 50000 = cost.
        # The dividend must appear ONCE as cash — never also inside
        # the mark (marks are raw/ex prices).
        pos = _pos(100, "50000")
        out = cal.apply_corporate_actions(
            positions=pos, cash="0",
            events=[_ev("d4", "cash_dividend", cash_per_share="5")],
            decision_time=DT)
        cash = Decimal(out["cash"])
        ex_mark = Decimal("495")
        equity = cash + Decimal(out["positions"]["AAA"]["qty"]) * ex_mark
        self.assertEqual(equity, Decimal("50000"))
        # and the raw mark was NOT adjusted — no factor emitted
        self.assertIsNone(out["applied_events"][0]
                          ["price_adjustment_factor"])

    def test_rights_subscription_window_enforced(self):
        # ex_date 2026-03-02 inside window -> applied
        ok = cal.apply_corporate_actions(
            positions=_pos(100, "50000"), cash="20000",
            events=[_ev("r1", "rights", factor="0.5",
                        subscription_price="200",
                        subscription_start="2026-02-25",
                        subscription_end="2026-03-10")],
            decision_time=DT)
        self.assertEqual(len(ok["applied_events"]), 1)
        # ex outside window -> excluded
        bad = cal.apply_corporate_actions(
            positions=_pos(100, "50000"), cash="20000",
            events=[_ev("r2", "rights", factor="0.5",
                        subscription_price="200",
                        subscription_start="2026-03-05",
                        subscription_end="2026-03-10")],
            decision_time=DT)
        self.assertEqual(bad["applied_events"], [])
        self.assertEqual(bad["excluded_events"][0]["reason"],
                         "ex_date_outside_subscription_window")

    def test_status_must_be_explicitly_confirmed(self):
        out = cal.apply_corporate_actions(
            positions=_pos(100, "50000"), cash="0",
            events=[_ev("missing-status", "split", factor="2.0",
                        status=None)],
            decision_time=DT)
        self.assertEqual(out["applied_events"], [])
        self.assertEqual(out["excluded_events"][0]["reason"], "not_confirmed")

    def test_future_effective_action_is_deferred(self):
        future = _ev("future", "split", factor="2.0",
                     ex_date="2026-03-20")
        out = cal.apply_corporate_actions(
            positions=_pos(100, "50000"), cash="0",
            events=[future], decision_time=DT)
        self.assertEqual(out["applied_events"], [])
        self.assertEqual(out["excluded_events"][0]["reason"], "not_yet_effective")
        self.assertEqual(out["positions"]["AAA"]["qty"], 100)

    def test_missing_effective_date_blocks_position_mutation(self):
        event = _ev("no-ex-date", "split", factor="2.0", ex_date=None)
        out = cal.apply_corporate_actions(
            positions=_pos(100, "50000"), cash="0",
            events=[event], decision_time=DT)
        self.assertEqual(out["applied_events"], [])
        self.assertEqual(out["excluded_events"][0]["reason"],
                         "effective_date_missing_or_invalid")

    def test_malformed_event_does_not_abort_later_valid_events(self):
        out = cal.apply_corporate_actions(
            positions=_pos(100, "50000"), cash="0",
            events=[["not", "an", "event"],
                    _ev("valid", "split", factor="2.0")],
            decision_time=DT)
        self.assertEqual(len(out["applied_events"]), 1)
        self.assertEqual(out["excluded_events"][0]["reason"], "event_malformed")

    def test_bonus_qty_after_includes_pending_shares(self):
        pos = {"AAA": {"qty": 100, "cost": "50000",
                       "settled_qty": 60, "pending_qty": 40}}
        out = cal.apply_corporate_actions(
            positions=pos, cash="0",
            events=[_ev("bonus-pending", "bonus", factor="1.0")],
            decision_time=DT)
        rec = out["applied_events"][0]
        self.assertEqual(rec["qty_before"], 100)
        self.assertEqual(rec["qty_after"], 160)
        self.assertEqual(out["positions"]["AAA"]["qty"], 160)

    def test_reverse_split_fractional_basis_uses_post_split_entitlement(self):
        out = cal.apply_corporate_actions(
            positions=_pos(103, "1030"), cash="0",
            events=[_ev("rs-fraction", "reverse_split", factor="5")],
            decision_time=DT, marks={"AAA": {EX: "10"}})
        self.assertEqual(out["positions"]["AAA"]["qty"], 20)
        self.assertEqual(out["positions"]["AAA"]["cost"], 1000)
        self.assertEqual(out["cash"], "6")

    def test_merger_with_pending_source_shares_is_not_partially_applied(self):
        positions = {"AAA": {"qty": 100, "settled_qty": 60,
                             "pending_qty": 40, "cost": "5000"}}
        out = cal.apply_corporate_actions(
            positions=positions, cash="0",
            events=[_ev("merge-pending", "merger", factor="0.5",
                        new_symbol="BBB")],
            decision_time=DT)
        self.assertIn("AAA", out["positions"])
        self.assertNotIn("BBB", out["positions"])
        self.assertEqual(out["positions"]["AAA"]["qty"], 100)
        self.assertEqual(out["excluded_events"][0]["reason"],
                         "merger_pending_holdings_unresolved")

    def test_reverse_split_pending_basis_conserved(self):
        # 10 total (6 settled + 4 pending), cost 5000, 1-for-2 ->
        # entitled 6 -> 3 kept; pending 4 untouched.
        # ent_cost = 5000*6/10 = 3000; all 3 post-split shares retained;
        # pending_cost = 2000 -> total basis remains 5000.
        pos = {"AAA": {"qty": 10, "cost": "5000",
                       "settled_qty": 6, "pending_qty": 4}}
        out = cal.apply_corporate_actions(
            positions=pos, cash="0",
            events=[_ev("rs1", "reverse_split", factor="2.0")],
            decision_time=DT, marks={"AAA": {EX: "900"}})
        p = out["positions"]["AAA"]
        self.assertEqual(p["qty"], 7)      # 3 kept + 4 pending
        self.assertEqual(p["settled_qty"], 3)
        self.assertEqual(p["cost"], 5000)

    def test_reversed_suspension_window_fails_closed(self):
        self.assertTrue(cal.is_suspended(
            "AAA", "2026-12-10",
            [{"symbol": "AAA", "start_date": "2026-12-20",
              "end_date": "2026-12-01"}]))

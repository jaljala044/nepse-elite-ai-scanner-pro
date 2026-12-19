"""Agent 11 — independent verification of sector rotation intelligence
(verified_sector_rotation.build_verified_sector_rotation).

Synthetic fixtures only; hand-computed expected values. Verifies window
returns, NEPSE-relative excess, median aggregation, weighted score,
mid-rank classification boundaries, and fail-closed evidence rules.
"""
import sys
import unittest
from datetime import date, timedelta

sys.path.insert(0, ".")
from app.verified_sector_rotation import (  # noqa: E402
    WINDOWS, WEIGHTS, build_verified_sector_rotation)

DIGEST = "b" * 64
CUTOFF = "2026-12-31T18:00:00+05:45"


def fixture(n=127, bank_ramp=True):
    dates = [(date(2026, 1, 1) + timedelta(days=i)).isoformat()
             for i in range(n)]
    members = {"BANK": ["AAA", "BBB"], "HYDRO": ["CCC", "DDD"]}
    membership = {
        s: {"status": "verified", "source_id": "master-v1",
            "source_payload_sha256": DIGEST,
            "effective_from": dates[0], "effective_to": None,
            "sector_code": sec}
        for sec, syms in members.items() for s in syms}
    stocks = []
    # BANK ramps +1/day (close=100+i); HYDRO flat 100
    for sym in ("AAA", "BBB"):
        for i, d in enumerate(dates):
            stocks.append({"symbol": sym, "session_date": d,
                           "close": 100 + i if bank_ramp else 100,
                           "source_validation_status": "verified",
                           "price_basis_status":
                               "verified_unadjusted_no_actions",
                           "corporate_action_status": "clear",
                           "source_id": "s-" + sym,
                           "source_payload_sha256": DIGEST,
                           "available_at": CUTOFF})
    for sym in ("CCC", "DDD"):
        for d in dates:
            stocks.append({"symbol": sym, "session_date": d,
                           "close": 100,
                           "source_validation_status": "verified",
                           "price_basis_status":
                               "verified_unadjusted_no_actions",
                           "corporate_action_status": "clear",
                           "source_id": "s-" + sym,
                           "source_payload_sha256": DIGEST,
                           "available_at": CUTOFF})
    bench = [{"record_type": "index_ohlcv", "index_code": "NEPSE",
              "session_date": d, "close": 100,
              "source_validation_status": "verified",
              "finality_status": "final", "source_id": "nepse",
              "source_payload_sha256": DIGEST,
              "available_at": CUTOFF} for d in dates]
    return dates, members, membership, stocks, bench


def call(data, **kw):
    dates, members, membership, stocks, bench = data
    args = dict(expected_sector_members=members,
                sector_membership=membership,
                verified_session_dates=dates,
                decision_time=CUTOFF)
    args.update(kw)
    return build_verified_sector_rotation(stocks, bench, **args)


class WindowAndWeightTests(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(WINDOWS, {"1W": 5, "1M": 21, "3M": 63,
                                   "6M": 126})
        self.assertEqual(sum(WEIGHTS.values()), 1.0)

    def test_exact_window_returns_flat_benchmark(self):
        # benchmark flat 100 -> nepse_return=0; BANK close=100+i
        # 6M window: start i=0 (100) end i=126 (226) -> 126.0%
        res = call(fixture())
        w = res["sectors"]["BANK"]["windows"]
        self.assertEqual(w["6M"]["median_return_pct"], 126.0)
        self.assertEqual(w["6M"]["nepse_return_pct"], 0.0)
        self.assertEqual(w["6M"]["median_excess_return_pct"], 126.0)
        # 1W: start i=121 (221) end i=126 (226) -> 2.2624%
        self.assertAlmostEqual(w["1W"]["median_return_pct"],
                               2.2624, places=3)
        # 1M: start i=105 (205) -> 10.2439%
        self.assertAlmostEqual(w["1M"]["median_return_pct"],
                               10.2439, places=3)
        # 3M: start i=63 (163) -> 38.6503%
        self.assertAlmostEqual(w["3M"]["median_return_pct"],
                               38.6503, places=3)

    def test_exact_weighted_score(self):
        res = call(fixture())
        bank = res["sectors"]["BANK"]
        expected = (0.2 * 2.2624 + 0.3 * 10.2439 +
                    0.3 * 38.6503 + 0.2 * 126.0)
        self.assertAlmostEqual(bank["weighted_excess_return_pct"],
                               round(expected, 4), places=3)
        hydro = res["sectors"]["HYDRO"]
        self.assertEqual(hydro["weighted_excess_return_pct"], 0.0)


class ClassificationTests(unittest.TestCase):
    def test_leading_boundary_and_neutral(self):
        res = call(fixture())
        self.assertEqual(res["status"], "observed")
        self.assertFalse(res["signals_enabled"])
        bank = res["sectors"]["BANK"]
        hydro = res["sectors"]["HYDRO"]
        # rank exactly 75.0 (boundary) + score>0 -> Leading
        self.assertEqual(bank["relative_strength_rank_pct"], 75.0)
        self.assertEqual(bank["classification"], "Leading")
        # rank 25.0 but score==0 (not <0) and no negative window ->
        # Neutral, never Lagging on zero score
        self.assertEqual(hydro["relative_strength_rank_pct"], 25.0)
        self.assertEqual(hydro["classification"], "Neutral")

    def test_all_flat_is_neutral(self):
        res = call(fixture(bank_ramp=False))
        for sec in ("BANK", "HYDRO"):
            self.assertEqual(res["sectors"][sec]["classification"],
                             "Neutral")
            self.assertEqual(res["sectors"][sec]
                             ["weighted_excess_return_pct"], 0.0)

    def test_lagging_requires_negative_score(self):
        # invert: make BANK fall, HYDRO flat -> BANK Lagging? score<0,
        # rank<=25 -> Lagging only if rank<=25; with 2 sectors rank=25.
        # rebuild with declining BANK (close=226-i)
        data = fixture()
        dates, members, membership, _, bench = data
        i_map = {d: i for i, d in enumerate(dates)}
        stocks = []
        for sym in ("AAA", "BBB"):
            for d in dates:
                stocks.append({"symbol": sym, "session_date": d,
                               "close": 226 - i_map[d],
                               "source_validation_status": "verified",
                               "price_basis_status":
                                   "verified_unadjusted_no_actions",
                               "corporate_action_status": "clear",
                               "source_id": "s-" + sym,
                               "source_payload_sha256": DIGEST,
                               "available_at": CUTOFF})
        for sym in ("CCC", "DDD"):
            for d in dates:
                stocks.append({"symbol": sym, "session_date": d,
                               "close": 100,
                               "source_validation_status": "verified",
                               "price_basis_status":
                                   "verified_unadjusted_no_actions",
                               "corporate_action_status": "clear",
                               "source_id": "s-" + sym,
                               "source_payload_sha256": DIGEST,
                               "available_at": CUTOFF})
        res = call((dates, members, membership, stocks, bench))
        bank = res["sectors"]["BANK"]
        self.assertLess(bank["weighted_excess_return_pct"], 0)
        self.assertEqual(bank["relative_strength_rank_pct"], 25.0)
        self.assertEqual(bank["classification"], "Lagging")


class FailClosedTests(unittest.TestCase):
    def test_short_calendar_insufficient(self):
        res = call(fixture(n=100))
        self.assertEqual(res["status"], "insufficient_evidence")
        self.assertFalse(res["signals_enabled"])

    def test_missing_member_session_not_filled(self):
        data = fixture()
        dates = data[0]
        victim = dates[-10]
        stocks = [r for r in data[3]
                  if not (r["symbol"] == "AAA"
                          and r["session_date"] == victim)]
        res = call((dates, data[1], data[2], stocks, data[4]))
        w1m = res["sectors"]["BANK"]["windows"]["1M"]
        # AAA missing inside 1M window -> coverage 1/2 = 50% < 80%
        self.assertEqual(w1m["status"], "insufficient_evidence")
        self.assertIsNone(w1m["median_excess_return_pct"])

    def test_unverified_membership_withholds(self):
        data = fixture()
        data[2]["AAA"]["status"] = "unverified"
        res = call(data)
        self.assertEqual(res["sectors"]["BANK"]["score_status"],
                         "insufficient_evidence")

    def test_duplicate_sector_assignment_rejected(self):
        data = fixture()
        members = {"BANK": ["AAA", "BBB"], "HYDRO": ["CCC", "AAA"]}
        with self.assertRaises(ValueError):
            call((data[0], members, data[2], data[3], data[4]))

    def test_future_decision_time_rejected_window(self):
        # decision_time before calendar end -> calendar truncated to
        # cutoff; <127 -> insufficient
        res = call(fixture(), decision_time="2026-02-01T00:00:00+05:45")
        self.assertEqual(res["status"], "insufficient_evidence")


if __name__ == "__main__":
    unittest.main()

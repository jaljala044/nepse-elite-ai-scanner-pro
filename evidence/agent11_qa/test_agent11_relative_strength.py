"""Agent 11 — independent verification of relative-strength math
(relative_strength_features.relative_strength_universe).

Synthetic fixtures only. Verifies: per-period excess returns vs NEPSE
benchmark, weighted aggregation (1w .20 / 1m .30 / 3m .30 / 6m .20),
mid-rank cross-sectional percentile, fail-closed coverage rules,
provenance enforcement, and no forward-fill/substitution.
"""
import sys
import unittest

sys.path.insert(0, ".")
from app.relative_strength_features import (  # noqa: E402
    PERIODS, PERIOD_WEIGHTS, relative_strength_universe)

SHA = "a" * 64
SRC = "src-qa"


def sessions(n=127):
    import datetime as dt
    d = dt.date(2024, 1, 1)
    return [str(d + dt.timedelta(days=i)) for i in range(n)]


def bench_rows(closes=None, dates=None):
    dates = dates or sessions()
    closes = closes or [100.0] * len(dates)
    return [{"record_type": "index_ohlcv", "index_code": "NEPSE",
             "session_date": d, "close": str(c),
             "source_validation_status": "verified",
             "finality_status": "final",
             "source_id": SRC, "source_payload_sha256": SHA}
            for d, c in zip(dates, closes)]


def stock_rows(closes_by_date, dates=None):
    dates = dates or sessions()
    return [{"session_date": d, "close": str(closes_by_date[d]),
             "source_validation_status": "verified",
             "price_basis_status": "verified_adjusted",
             "corporate_action_status": "adjusted_verified",
             "source_id": SRC, "source_payload_sha256": SHA}
            for d in dates if d in closes_by_date]


class RSReferenceMathTests(unittest.TestCase):
    """Benchmark flat at 100 -> all benchmark returns 0 -> excess =
    stock period returns exactly."""

    def _fixture(self):
        dates = sessions()
        # A: 100 everywhere except final session 200 -> every period
        # return = (200/100-1)*100 = 100%
        a = {d: (200.0 if d == dates[-1] else 100.0) for d in dates}
        # B, C: flat 100 -> all returns 0
        b = {d: 100.0 for d in dates}
        c = {d: 50.0 for d in dates}
        secs = {"AAA": stock_rows(a, dates),
                "BBB": stock_rows(b, dates),
                "CCC": stock_rows(c, dates)}
        return relative_strength_universe(
            secs, bench_rows(dates=dates),
            expected_symbols=["AAA", "BBB", "CCC"])

    def test_period_weights_and_windows(self):
        self.assertEqual(PERIODS, {"1w": 5, "1m": 21, "3m": 63,
                                   "6m": 126})
        self.assertEqual(sum(PERIOD_WEIGHTS.values()), 1.0)

    def test_excess_return_math_exact(self):
        res = self._fixture()
        a = res["results"]["AAA"]
        for p in PERIODS:
            m = a["periods"][p]
            self.assertEqual(m["benchmark_return_pct"], 0.0)
            self.assertEqual(m["stock_return_pct"], 100.0)
            self.assertEqual(m["excess_return_pct"], 100.0)
            self.assertEqual(m["intervals"], PERIODS[p])
        # weighted excess = 100 * sum(weights) = 100
        self.assertEqual(a["weighted_excess_return_pct"], 100.0)

    def test_percentile_and_rank(self):
        res = self._fixture()
        r = res["results"]
        # values: AAA=100, BBB=0, CCC=0 (eligible=3)
        self.assertEqual(r["AAA"]["score"], 100.0)
        self.assertEqual(r["AAA"]["rank"], 1)
        # mid-rank tie: (less=0 + (equal=2+1)/2)/3*100 = 50.0
        self.assertEqual(r["BBB"]["score"], 50.0)
        self.assertEqual(r["CCC"]["score"], 50.0)
        self.assertEqual(r["BBB"]["rank"], 2)
        self.assertEqual(res["status"], "observed")
        self.assertEqual(res["eligible_symbols"], 3)
        self.assertEqual(res["universe_coverage_pct"], 100.0)

    def test_not_a_probability_labelled(self):
        res = self._fixture()
        for sym in ("AAA", "BBB", "CCC"):
            self.assertIn("not_probability",
                          res["results"][sym]["interpretation"])
            self.assertEqual(res["results"][sym]["score_status"],
                             "observed")


class RSFailClosedTests(unittest.TestCase):
    def test_insufficient_benchmark_history(self):
        dates = sessions(100)  # < 127 required
        secs = {"AAA": stock_rows({d: 100.0 for d in dates}, dates)}
        res = relative_strength_universe(
            secs, bench_rows(dates=dates), expected_symbols=["AAA"])
        self.assertEqual(res["status"], "insufficient_evidence")
        self.assertIsNone(res["results"].get("AAA", {}).get("score"))

    def test_single_eligible_symbol_no_score(self):
        dates = sessions()
        secs = {"AAA": stock_rows({d: 100.0 for d in dates}, dates),
                "BBB": stock_rows({d: 100.0 for d in dates}, dates)}
        # BBB missing all rows -> only AAA eligible (<2 required)
        secs["BBB"] = []
        res = relative_strength_universe(
            secs, bench_rows(dates=dates),
            expected_symbols=["AAA", "BBB"])
        self.assertEqual(res["status"], "insufficient_evidence")
        self.assertIsNone(res["results"]["AAA"]["score"])
        self.assertEqual(res["results"]["AAA"]["score_status"],
                         "insufficient_evidence")

    def test_missing_exact_session_excludes_symbol(self):
        dates = sessions()
        a = {d: 100.0 for d in dates}
        del a[dates[10]]  # one missing benchmark session
        secs = {"AAA": stock_rows(a, dates),
                "BBB": stock_rows({d: 100.0 for d in dates}, dates),
                "CCC": stock_rows({d: 100.0 for d in dates}, dates)}
        res = relative_strength_universe(
            secs, bench_rows(dates=dates),
            expected_symbols=["AAA", "BBB", "CCC"])
        self.assertIn("AAA", res["excluded_symbols"])
        self.assertNotIn("AAA", res["results"])
        self.assertEqual(res["eligible_symbols"], 2)

    def test_unverified_provenance_excluded(self):
        dates = sessions()
        bad = [{"session_date": d, "close": "100",
                "source_validation_status": "verified",
                "price_basis_status": "verified_adjusted",
                "corporate_action_status": "adjusted_verified",
                "source_id": SRC,
                "source_payload_sha256": "NOT_A_DIGEST"}
               for d in dates]
        secs = {"AAA": bad,
                "BBB": stock_rows({d: 100.0 for d in dates}, dates),
                "CCC": stock_rows({d: 100.0 for d in dates}, dates)}
        res = relative_strength_universe(
            secs, bench_rows(dates=dates),
            expected_symbols=["AAA", "BBB", "CCC"])
        self.assertIn("AAA", res["excluded_symbols"])
        self.assertEqual(res["eligible_symbols"], 2)

    def test_unverified_price_basis_excluded(self):
        dates = sessions()
        rows = stock_rows({d: 100.0 for d in dates}, dates)
        for r in rows:
            r["corporate_action_status"] = "pending_review"
        secs = {"AAA": rows,
                "BBB": stock_rows({d: 100.0 for d in dates}, dates),
                "CCC": stock_rows({d: 100.0 for d in dates}, dates)}
        res = relative_strength_universe(
            secs, bench_rows(dates=dates),
            expected_symbols=["AAA", "BBB", "CCC"])
        self.assertIn("AAA", res["excluded_symbols"])

    def test_duplicate_session_rejected(self):
        dates = sessions()
        rows = stock_rows({d: 100.0 for d in dates}, dates)
        rows.append(dict(rows[0]))  # duplicate session_date
        secs = {"AAA": rows,
                "BBB": stock_rows({d: 100.0 for d in dates}, dates),
                "CCC": stock_rows({d: 100.0 for d in dates}, dates)}
        with self.assertRaises(ValueError):
            relative_strength_universe(
                secs, bench_rows(dates=dates),
                expected_symbols=["AAA", "BBB", "CCC"])

    def test_expected_symbols_must_be_unique(self):
        with self.assertRaises(ValueError):
            relative_strength_universe(
                {}, bench_rows(), expected_symbols=["AAA", "AAA"])

    def test_coverage_below_80pct_no_scores(self):
        dates = sessions()
        secs = {"AAA": stock_rows({d: 100.0 for d in dates}, dates),
                "BBB": [], "CCC": [], "DDD": [], "EEE": []}
        res = relative_strength_universe(
            secs, bench_rows(dates=dates),
            expected_symbols=["AAA", "BBB", "CCC", "DDD", "EEE"])
        self.assertEqual(res["status"], "insufficient_evidence")
        self.assertIsNone(res["results"]["AAA"]["score"])


if __name__ == "__main__":
    unittest.main()
